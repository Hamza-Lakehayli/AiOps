"""Paired, resumable CPU evaluation of a local Qwen BGL workflow."""

import argparse
import hashlib
import json
from collections import defaultdict
from datetime import datetime, timezone
from pathlib import Path
from time import monotonic

import numpy as np

from .bgl import write_json
from .early_warning import load_frozen, score_features
from .early_warning_data import MIN_LEAD, RECENT_WINDOW, iter_labelled_rows, load_episodes
from .early_warning_metrics import WarningPolicy
from .qwen_inputs import InvocationGate, LogEvent, prepare_window
from .warning_quality import OUTPUT_NAME, POLICIES, last_severity, open_events, severity_times
from .windows import HORIZON, WINDOW, json_rows

SPLITS = ("validation", "test")
DAY = 86400


def seal(value):
    return hashlib.sha256(json.dumps(value, sort_keys=True, separators=(",", ":")).encode()).hexdigest()


def ordering(split, location, value):
    return hashlib.sha256(f"bgl-qwen-v4:{split}:{location}:{value}".encode()).hexdigest()


def within_day(tick):
    return HORIZON <= tick % DAY < DAY - HORIZON


def schedule(artifacts, split):
    gate = InvocationGate()
    scheduled = set()
    for location, tick, features in json_rows(artifacts / f"decisions.{split}.jsonl"):
        # These frozen causal features exactly encode the live gate predicates.
        eligible = any(features[1:6]) or features[-1] <= RECENT_WINDOW
        if gate.admit(location, tick, eligible):
            scheduled.add((location, tick))
    return scheduled


def complete_panel(scheduled, split, cap):
    days = defaultdict(list)
    for location, tick in scheduled:
        if within_day(tick):
            days[location, tick // DAY].append(tick)
    selected, decisions = [], []
    for location, day in sorted(days, key=lambda pair: ordering(
        split, pair[0], datetime.fromtimestamp(pair[1] * DAY, timezone.utc).date().isoformat()
    )):
        ticks = sorted(days[location, day])
        if len(decisions) + len(ticks) <= cap:
            selected.append([location, day])
            decisions.extend([location, tick] for tick in ticks)
    return {"days": selected, "keys": decisions}


def label_panels(artifacts, split, scheduled, complete, cap, reused_cases=None):
    days = {tuple(day) for day in complete["days"]}
    positive, negative, cases, complete_rows = {}, {}, {}, {}
    covered, scheduled_covered = set(), set()
    eligible, eligible_scheduled = 0, 0
    for location, tick, features, onset in iter_labelled_rows(artifacts, split):
        key = (location, tick)
        eligible += 1
        is_scheduled = key in scheduled
        eligible_scheduled += is_scheduled
        usable = onset is not None and MIN_LEAD <= onset - tick < HORIZON
        if usable:
            covered.add((location, onset))
            if is_scheduled:
                scheduled_covered.add((location, onset))
        row = (location, tick, onset, features)
        day = (location, tick // DAY)
        if day in days and within_day(tick):
            complete_rows[key] = row
        if not is_scheduled:
            continue
        if reused_cases is not None:
            if key in reused_cases:
                cases[key] = row
        elif usable:
            old = positive.get((location, onset))
            if old is None or tick < old[1]:
                positive[location, onset] = row
        elif onset is None:
            old = negative.get(day)
            if old is None or ordering(split, *key) < ordering(split, old[0], old[1]):
                negative[day] = row
    if reused_cases is None:
        order = lambda row: ordering(split, row[0], row[1])
        chosen = sorted(positive.values(), key=order)[:cap] + sorted(negative.values(), key=order)[:cap]
        dispatch_order = lambda row: ordering(f"{split}:case-order", row[0], row[1])
        cases = {(loc, tick): (loc, tick, onset, features)
                 for loc, tick, onset, features in sorted(chosen, key=dispatch_order)}
    episodes = [(loc, start) for loc, start, _ in load_episodes(artifacts, split)]
    same_day = [(loc, start) for loc, start in episodes if (loc, start // DAY) in days
                and start % DAY >= HORIZON]
    stats = dict(eligible=eligible, scheduled=len(scheduled), eligible_scheduled=eligible_scheduled,
                 episodes=len(episodes), covered=len(covered), scheduled_covered=len(scheduled_covered))
    return complete_rows, cases, same_day, stats


def read_checkpoint(path, provenance):
    completed = {}
    if not path.exists():
        return completed
    with path.open("r+b") as stream:
        while True:
            offset = stream.tell()
            line = stream.readline()
            if not line:
                break
            try:
                row = json.loads(line)
            except (ValueError, UnicodeError):
                if not line.endswith(b"\n") and not stream.read(1):
                    stream.truncate(offset)
                    break
                raise
            key = (row["location"], row["tick"])
            if row["provenance"] != provenance or key in completed:
                raise ValueError("Checkpoint has mixed provenance or duplicate decision keys")
            completed[key] = row
            if not line.endswith(b"\n"):
                stream.write(b"\n")
    return completed


def run_keys(artifacts, output, keys, qwen, provenance, completed, deadline, *, include_evidence=True):
    failures = 0
    with open_events(artifacts) as db, (output / "qwen-decisions.jsonl").open("a", encoding="utf-8") as stream:
        for location, tick in keys:
            if (location, tick) in completed:
                continue
            if monotonic() + 2 * qwen.timeout + 5 > deadline:
                return False
            events = [LogEvent(*row) for row in db.execute(
                "SELECT event_id,ts,location,level,component,message FROM events "
                "WHERE location=? AND ts>=? AND ts<? ORDER BY ts,event_id",
                (location, tick - WINDOW, tick))]
            window = prepare_window(location, tick, events)
            if not window.eligible:
                raise ValueError(f"Offline/live gate mismatch for {location} at {tick}")
            result = qwen(window)
            if not include_evidence:
                result = {name: value for name, value in result.items() if name not in ("evidence", "reason")}
            entry = dict(location=location, tick=tick, provenance=provenance,
                         input_hash=seal(window.payload()), result=result)
            stream.write(json.dumps(entry, ensure_ascii=True, allow_nan=False) + "\n")
            stream.flush()
            completed[location, tick] = entry
            print(f"{len(completed)} {location} {tick} {result['status']} {result['seconds']}s", flush=True)
            failures = failures + 1 if result["status"] in ("timeout", "unavailable") else 0
            if failures == 3:
                return False
    return True


def numeric_scores(rows, frozen):
    if not rows:
        return {"rule": [], "recent": []}
    return score_features([row[3] for row in rows], frozen["models"])


def compare_complete(artifacts, rows, episodes, frozen, selected, completed):
    keys = sorted(rows)
    sequence = [rows[key] for key in keys]
    scores = numeric_scores(sequence, frozen)
    decisions = [row[:3] for row in sequence]
    results = {}
    with open_events(artifacts) as db:
        latest = []
        for location in sorted({loc for loc, _ in keys}):
            ticks = [tick for loc, tick in keys if loc == location]
            times = severity_times(db, location, ticks[0] - WINDOW, ticks[-1])
            latest.extend(last_severity(times, tick) for tick in ticks)
    for name, variant in (("baseline", "rule"), ("selected", "rule"), ("v3_recent", "recent")):
        cooldown, gated = POLICIES[selected] if name == "selected" else (300, False)
        results[name] = WarningPolicy(decisions, scores[variant], episodes).run(
            frozen["policies"][variant]["threshold"], trace=False, cooldown=cooldown,
            latest_severity=latest if gated else None, scope="day")
    answers = [completed.get(key, {}).get("result", {}) for key in keys]
    warning = [int(answer.get("status") == "valid" and answer.get("decision") == "warn") for answer in answers]
    results["qwen"] = WarningPolicy(decisions, warning, episodes).run(1, trace=False, scope="day")
    return results


def compare_cases(rows, frozen, completed):
    keys = sorted(rows)
    scores = numeric_scores([rows[key] for key in keys], frozen)
    result = {name: dict(true_warn=0, false_warn=0, positive=0, negative=0)
              for name in ("rule", "recent", "qwen")}
    valid_only = {name: counts.copy() for name, counts in result.items()}
    disagreements = []
    for index, key in enumerate(keys):
        onset = rows[key][2]
        answer = completed.get(key, {}).get("result", {})
        valid = answer.get("status") == "valid"
        qwen_warns = valid and answer.get("decision") == "warn"
        calls = {name: bool(frozen["policies"][name]["threshold"] is not None
                            and scores[name][index] >= frozen["policies"][name]["threshold"])
                 for name in ("rule", "recent")}
        if valid and any(warns != qwen_warns for warns in calls.values()):
            disagreements.append(dict(location=key[0], tick=key[1], positive=onset is not None,
                                      qwen=answer["decision"], **calls))
        calls["qwen"] = qwen_warns
        for name, warns in calls.items():
            denominator, warning = ("positive", "true_warn") if onset is not None else ("negative", "false_warn")
            result[name][denominator] += 1
            result[name][warning] += warns
            if valid:
                valid_only[name][denominator] += 1
                valid_only[name][warning] += warns
    return dict(matched=result, valid_only=valid_only, disagreements=disagreements)


def completion(keys, completed):
    results = [completed[key]["result"] for key in keys if key in completed]
    times = [result["seconds"] for result in results]
    valid_times = [result["seconds"] for result in results if result["status"] == "valid"]
    return dict(planned=len(keys), attempted=len(results),
                status_counts={status: sum(result["status"] == status for result in results)
                               for status in ("valid", "invalid", "timeout", "unavailable")},
                abstentions=sum(result.get("decision") == "abstain" for result in results),
                attempted_p50_p95=np.percentile(times, [50, 95]).tolist() if times else None,
                valid_p50_p95=np.percentile(valid_times, [50, 95]).tolist() if valid_times else None)


def save_report(output, report):
    write_json(output / "qwen-comparison.json", report)
    lines = ["# Qwen3.5:4B — paired BGL comparison", "",
             "CPU-budgeted panels; the BGL test period is retrospective. Case/control counts are diagnostic.",
             "", f"Model digest: `{report['runtime']['digest']}`.", ""]
    for split, data in report["splits"].items():
        lines.extend([f"## {split}", ""])
        for name in ("complete", "case_control"):
            info = data[name]["completion"]
            lines.append(f"- {name}: {info['attempted']}/{info['planned']} attempted, "
                         f"{info['status_counts']['valid']} valid, {info['abstentions']} abstentions; "
                         f"p50/p95 seconds {info['attempted_p50_p95']}.")
        for name, result in data["complete"]["invocation_matched"].items():
            lines.append(f"- Matched complete panel, {name}: {result['actionable']}/{result['episodes_covered']} "
                         f"covered episodes anticipated; {result['non_actionable']} non-actionable warnings; "
                         f"{result['non_actionable_per_day']} per monitored location-day; "
                         f"median lead {result['median_lead_seconds']} s.")
        for name, result in data["case_control"]["matched"].items():
            lines.append(f"- Matched case/control, {name}: {result['true_warn']}/{result['positive']} "
                         f"positive cases warned; {result['false_warn']}/{result['negative']} controls warned.")
        lines.append("")
    (output / "qwen-comparison.md").write_text("\n".join(lines), encoding="utf-8")


def compare_citations(artifacts, output, deadline):
    from collections import Counter
    from .qwen_agents import LocalQwen

    panel = json.loads((artifacts / OUTPUT_NAME / "qwen-panels.json").read_text(encoding="utf-8"))
    validation = panel["splits"]["validation"]
    keys = sorted({tuple(key) for key in validation["complete"]["keys"] + validation["case_keys"]},
                  key=lambda key: ordering("validation-citations", *key))[:4]
    models = {"baseline": LocalQwen(timeout=120), "candidate": LocalQwen(timeout=120, citation_revision=True)}
    report = dict(split="validation", keys=keys, variants={})
    for name, model in models.items():
        directory = output / name
        directory.mkdir(parents=True, exist_ok=True)
        module = Path(__file__).with_name("qwen_agents.py")
        provenance = seal(dict(runtime=model.info, keys=keys, source=hashlib.sha256(module.read_bytes()).hexdigest()))
        completed = read_checkpoint(directory / "qwen-decisions.jsonl", provenance)
        run_keys(artifacts, directory, keys, model, provenance, completed, deadline, include_evidence=False)
        report["variants"][name] = dict(
            runtime=model.info, provenance=provenance, completion=completion(keys, completed),
            rejections=dict(Counter(
                f"{row['result']['stage']}:{row['result']['rejection']}" for row in completed.values()
                if "rejection" in row["result"])),
        )
        write_json(output / "citation-comparison.json", report)
    return report


def main():
    from .qwen_agents import LocalQwen

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("command", choices=("compare", "compare-citations"))
    parser.add_argument("--artifacts", type=Path, default=Path("artifacts/logml"))
    parser.add_argument("--max-hours", type=float, default=4)
    parser.add_argument("--reuse-panels", type=Path)
    parser.add_argument("--output", type=Path)
    parser.add_argument("--smoke", type=Path)
    args = parser.parse_args()
    if not np.isfinite(args.max_hours) or args.max_hours <= 0:
        parser.error("--max-hours must be positive and finite")
    started = monotonic()
    deadline = started + args.max_hours * 3600
    default_output = args.artifacts / OUTPUT_NAME
    if args.command == "compare-citations":
        output = args.output or default_output / "citation-validation"
        result = compare_citations(args.artifacts, output, min(deadline, started + 2700))
        print(json.dumps(result))
        return
    output = args.output or default_output
    output.mkdir(parents=True, exist_ok=True)
    smoke = json.loads((args.smoke or default_output / "smoke.json").read_text())
    timeout = max(30, min(120, 2 * smoke["p95"]))
    qwen = LocalQwen(timeout=timeout, adapter=smoke["runtime"]["adapter"])
    cap, case_cap = (64 if smoke["median"] <= 20 else 32 if smoke["median"] <= 60 else 16,
                     12 if smoke["median"] <= 60 else 6)
    if 2 * (cap + 2 * case_cap) * smoke["median"] > args.max_hours * 3600:
        cap, case_cap = 8, 4
    frozen = load_frozen(args.artifacts)
    policy_file = default_output / "policy-selection.json"
    selected = json.loads(policy_file.read_text())["selected"] if policy_file.is_file() else "baseline"
    panel_file = output / "qwen-panels.json"
    if args.reuse_panels and args.reuse_panels.resolve() == panel_file.resolve():
        parser.error("--reuse-panels requires a separate --output directory")
    saved = args.reuse_panels or panel_file
    panel = json.loads(saved.read_text()) if saved.is_file() else {}
    input_hashes = {}
    for name in ("splits.json", "early-warning/manifest.json", *(f"decisions.{split}.jsonl" for split in SPLITS)):
        with (args.artifacts / name).open("rb") as stream:
            input_hashes[name] = hashlib.file_digest(stream, "sha256").hexdigest()
    graph_code = {name: hashlib.sha256(Path(__file__).with_name(name).read_bytes()).hexdigest()
                  for name in ("qwen_agents.py", "qwen_inputs.py")}
    provenance = seal({"runtime": qwen.info, "inputs": input_hashes, "graph_code": graph_code})
    if panel and panel["inputs"] != input_hashes:
        raise ValueError("Panel input files have changed")
    if args.reuse_panels and not panel:
        raise ValueError("--reuse-panels requires a sealed CPU panel manifest")
    if not panel:
        panel = dict(inputs=input_hashes, runtime=qwen.info, graph_code=graph_code, selected_policy=selected,
                     complete_cap=cap, case_cap=case_cap, splits={})
    elif panel["graph_code"] != graph_code or panel["selected_policy"] != selected:
        raise ValueError("Graph or validation-selected policy differs from the sealed panel")
    schedules = {split: schedule(args.artifacts, split) for split in SPLITS}
    for split in SPLITS:
        panel["splits"].setdefault(split, {}).setdefault(
            "complete", complete_panel(schedules[split], split, panel["complete_cap"]))
    completed = read_checkpoint(output / "qwen-decisions.jsonl", provenance)
    write_json(panel_file, panel)
    full_keys = [key for split in SPLITS for key in panel["splits"][split]["complete"]["keys"]]
    online = run_keys(args.artifacts, output, full_keys, qwen, provenance, completed, deadline)
    truth_hashes = {}
    for split in SPLITS:
        name = f"episodes.{split}.jsonl"
        with (args.artifacts / name).open("rb") as stream:
            truth_hashes[name] = hashlib.file_digest(stream, "sha256").hexdigest()
    if panel.setdefault("truth", truth_hashes) != truth_hashes:
        raise ValueError("Episode truth differs from the sealed panel")
    data = {}
    for split in SPLITS:
        config = panel["splits"][split]
        complete_rows, cases, episodes, stats = label_panels(
            args.artifacts, split, schedules[split], config["complete"], panel["case_cap"],
            {tuple(key) for key in config["case_keys"]} if "case_keys" in config else None)
        config.setdefault("case_keys", [list(key) for key in cases])
        if {tuple(key) for key in config["case_keys"]} != cases.keys():
            raise ValueError(f"Saved case keys are no longer eligible for {split}")
        data[split] = complete_rows, cases, episodes, stats
    write_json(panel_file, panel)
    case_keys = [key for split in SPLITS for key in panel["splits"][split]["case_keys"]]
    if online:
        run_keys(args.artifacts, output, case_keys, qwen, provenance, completed, deadline)
    report = dict(runtime=qwen.info, provenance=provenance, selected_policy=selected, splits={})
    policy_results = default_output / "policies.json"
    if policy_results.is_file():
        report["full_numeric"] = json.loads(policy_results.read_text())
    for split, (rows, cases, episodes, stats) in data.items():
        complete_keys = {tuple(key) for key in panel["splits"][split]["complete"]["keys"]}
        paired = {key: rows[key] for key in complete_keys & rows.keys()}
        valid = {key: row for key, row in paired.items() if
                 completed.get(key, {}).get("result", {}).get("status") == "valid"}
        report["splits"][split] = dict(gate=stats, complete=dict(
            completion=completion(complete_keys, completed),
            end_to_end=compare_complete(args.artifacts, rows, episodes, frozen, selected, completed),
            invocation_matched=compare_complete(args.artifacts, paired, episodes, frozen, selected, completed),
            valid_only=compare_complete(args.artifacts, valid, episodes, frozen, selected, completed)),
            case_control=dict(completion=completion(cases.keys(), completed), **compare_cases(cases, frozen, completed)))
    report["elapsed_seconds"] = round(monotonic() - started, 2)
    save_report(output, report)
    print(json.dumps({split: {name: info[name]["completion"] for name in ("complete", "case_control")}
                      for split, info in report["splits"].items()}), flush=True)


if __name__ == "__main__":
    main()
