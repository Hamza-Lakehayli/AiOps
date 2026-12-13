"""Evaluate frozen BGL models in a disjoint band of locations at the original test dates."""

import argparse
from bisect import bisect_right
from collections import defaultdict
from pathlib import Path
from time import perf_counter

import numpy as np
from sklearn.metrics import average_precision_score, precision_recall_curve
from threadpoolctl import threadpool_limits

from .bgl_challenger import ROOT, enrich, load_models, prediction_scores
from .early_warning import load_frozen, score_logistic
from .early_warning_data import iter_feature_rows
from .early_warning_metrics import WarningPolicy
from .v6_evidence import digest, publish, read, sources, verify
from .warning_quality import open_events
from .windows import build_episodes, included, iter_decisions


def reserved(location):
    return included(location, 10) and not included(location, 5)


def replication_rows(root):
    low, high = read(root / "splits.json")["bounds"]["test"]
    episodes, keys, active, matrices = [], [], [], []
    with open_events(root) as db:
        locs = [loc for loc, in db.execute("SELECT DISTINCT location FROM events ORDER BY location") if reserved(loc)]
        for loc in locs:
            labels = db.execute("SELECT ts FROM labels WHERE location=? ORDER BY ts", (loc,))
            spans = [(a, b) for a, b in build_episodes(ts for ts, in labels) if low <= a <= b < high]
            episodes.extend((loc, a) for a, _ in spans)
            starts = [a for a, _ in spans]
            events = db.execute("SELECT ts,level,component,message FROM events WHERE location=? AND ts>=? "
                                "AND ts<? ORDER BY ts,event_id", (loc, low, high)).fetchall()
            ticks = [t for t, _ in iter_decisions(events) if low + 1800 <= t <= high - 600]
            if not ticks:
                continue
            features = list(enrich(events, iter_feature_rows(events, ticks)))
            if len(features) != len(ticks):
                raise ValueError("Mismatched replication keys")
            matrices.append(np.asarray(features, dtype=np.float32))
            for tick in ticks:
                i = bisect_right(starts, tick)
                in_episode = bool(i and tick <= spans[i-1][1])
                # Active ticks consume operational cooldown, but cannot claim a later episode.
                onset = starts[i] if not in_episode and i < len(starts) and starts[i] < tick + 600 else None
                keys.append((loc, tick, onset))
                active.append(in_episode)
    if not matrices:
        raise ValueError("No replication locations; full BGL database required")
    return keys, np.concatenate(matrices), np.asarray(active), episodes


def paired_gain(result, rule):
    keys = sorted(rule["by_location"])
    pairs = np.asarray([(rule["by_location"][k]["total"],
                         result["by_location"][k]["actionable"] - rule["by_location"][k]["actionable"])
                        for k in keys if rule["by_location"][k]["total"]])
    samples = []
    if len(pairs):
        rng = np.random.default_rng(42)
        for _ in range(1000):
            n, gain = pairs[rng.integers(len(pairs), size=len(pairs))].sum(axis=0)
            if n:
                samples.append(gain/n)
    return dict(clusters=len(pairs), draws=1000, excluded=1000-len(samples),
                contributing=sum(bool(loc["covered"]) for loc in rule["by_location"].values()),
                interval=np.percentile(samples, [2.5, 97.5]).tolist() if samples else None)


def compare(keys, episodes, scores, thresholds):
    reports = {}
    labels = np.asarray([onset is not None for _, _, onset in keys])
    useful = np.asarray([onset is not None and onset-t >= 60 for _, t, onset in keys])
    for name, values in scores.items():
        result = WarningPolicy(keys, values, episodes).run(thresholds[name])
        result.pop("trace")
        result.pop("lead_times")
        result["uncovered"] = len(episodes) - result["episodes_covered"]
        result["useful_precision"] = result["actionable"]/result["warnings"] if result["warnings"] else None
        for target, truth in (("10m", labels), ("useful", useful)):
            measurable = len(np.unique(truth)) == 2
            result[f"ap_{target}"] = float(average_precision_score(truth, values)) if measurable else None
            if measurable:
                precision, recall, grid = precision_recall_curve(truth, values)
                result[f"pr_{target}"] = dict(precision=precision.tolist(), recall=recall.tolist(), thresholds=grid.tolist())
        reports[name] = result
    for name, result in reports.items():
        result["gain_vs_rule"] = paired_gain(result, reports["rule"])
    for result in reports.values():
        del result["by_location"]
    return reports


def clip_timings(root, models):
    from logml_demo.scenario import DEFAULT_SCENARIO, iter_logs, load_scenario
    from logml_demo.scoring import LiveScorer

    scenario = load_scenario(DEFAULT_SCENARIO)
    logs = list(iter_logs(root, DEFAULT_SCENARIO))
    timers = defaultdict(list)
    start = perf_counter()
    scorer = LiveScorer.load(root, location=scenario["location"], embedding_device="cpu")
    cold = perf_counter() - start
    early = scorer.early_warning
    index = 0
    begin = perf_counter()
    for tick in range(scenario["visible_start_epoch"], scenario["visible_end_epoch_exclusive"] + 1, 60):
        while index < len(logs) and logs[index]["ts"] < tick:
            scorer.push_log(logs[index])
            index += 1
        before = perf_counter()
        window = scorer._window(tick)
        if window is None:
            continue
        features, events = window
        x = np.asarray(features[:9], dtype=np.float32).reshape(1, 9)
        extra = next(enrich([item[:4] for item in events], [(tick, features)]))
        after_features = perf_counter()
        prior = len(scorer._message_cache)
        vec = scorer._window_embeddings(events)
        after_encoder = perf_counter()
        scorer._positive_probability(scorer.models["structured"], x)
        scorer._positive_probability(scorer.models["hybrid"], np.column_stack([x, vec.reshape(1, -1)]))
        after_forests = perf_counter()
        score_logistic(np.asarray(features), early["models"]["recent"])
        after_logistic = perf_counter()
        models["extended"].predict_proba(np.asarray([extra], dtype=np.float32))
        finish = perf_counter()
        bucket = "encoder_cached" if prior == len(scorer._message_cache) else "encoder_uncached"
        for name, interval in (("features", after_features-before), (bucket, after_encoder-after_features),
                               ("forests", after_forests-after_encoder), ("logistic", after_logistic-after_forests),
                               ("extended", finish-after_logistic), ("tick", finish-before)):
            timers[name].append(interval * 1000)
    return dict(device="cpu", scope="unpaced local scoring; excludes Kafka, includes empty ticks in elapsed time",
                cold_live_load_s=cold, scored=len(timers["tick"]), elapsed_s=perf_counter()-begin,
                stages_ms={k: dict(samples=len(v), p50_p95=np.percentile(v, [50, 95]).tolist())
                           for k,v in timers.items()})


def evaluate(fit, out, root=ROOT):
    def build(_):
        models = load_models(fit, root)
        policy = read(fit / "policy.json")
        keys, features, active, episodes = replication_rows(root)
        scores = prediction_scores(features, models, load_frozen(root))
        filtered = [key for key, skip in zip(keys, active, strict=True) if not skip]
        held = compare(filtered, episodes, {n: v[~active] for n, v in scores.items()}, policy["thresholds"])
        operational = compare(keys, episodes, scores, policy["thresholds"])
        trial = held[policy["candidate"]]
        gain = trial["gain_vs_rule"]
        decision = "retain_rule"
        if gain["contributing"] < 10 or not gain["interval"]:
            decision = "inconclusive"
        elif (policy["candidate"] != "rule" and gain["interval"][0] > 0 and trial["within_budget"]
              and trial["non_actionable"] <= held["rule"]["non_actionable"]):
            decision = "candidate_for_replication"
        return dict(verdict=decision, policy=policy, band="5 <= hash % 100 < 10", eligible=len(filtered),
                    total=len(keys), retrospective=held, operational=operational, replay=clip_timings(root, models))
    with threadpool_limits(limits=2):
        return publish(out, dict(fit=verify(fit), code=sources("bgl_replication"),
                                 clip=digest(Path("artifacts/demo/scenario.json"))), build)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("command", choices=["evaluate"])
    parser.add_argument("--fit", type=Path, required=True)
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args()
    result = evaluate(args.fit, args.out)
    print(result["verdict"], result["eligible"], result["replay"])
    for method, row in result["retrospective"].items():
        print(method, row["actionable"], row["episodes_covered"], row["gain_vs_rule"])
