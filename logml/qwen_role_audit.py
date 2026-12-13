"""Matched, resumable comparison of local Qwen decisions on V4 validation keys."""

import argparse
import json
import platform
from collections import Counter, defaultdict
from pathlib import Path
from time import monotonic

import numpy as np

from .qwen_agents import (BASE_URL, DECIDE_PROMPT, MODEL, RANK_PROMPT, SETTINGS, ChatOllama,
                          Decision, LocalQwen, Ranking, build_graph, citation_schema, run_graph, tracing_context)
from .qwen_benchmark import label_panels, ordering, read_checkpoint, schedule, seal
from .qwen_inputs import LogEvent, prepare_window
from .v6_evidence import digest, publish, read, sources, verify
from .warning_quality import open_events

ARMS = ("default", "constrained", "direct")
ROOT = Path("artifacts/logml")


def panels():
    folder = ROOT / "v4-warning-quality"
    archive = read(folder / "qwen-panels.json")
    for name, expected in {**archive["inputs"], **archive["truth"]}.items():
        if "test" not in name and digest(ROOT / name) != expected:
            raise ValueError(f"Changed validation data: {name}")
    panel = archive["splits"]["validation"]
    pilot = set(map(tuple, read(folder / "citation-validation/citation-comparison.json")["keys"]))
    keys = set(map(tuple, panel["complete"]["keys"] + panel["case_keys"])) - pilot
    if len(keys) != 24:
        raise ValueError("Expected exactly 24 non-pilot validation keys")
    complete, cases, _, _ = label_panels(ROOT, "validation", schedule(ROOT, "validation"), panel["complete"],
                                        archive["case_cap"], set(map(tuple, panel["case_keys"])))
    days = defaultdict(set)
    for loc, tick in panel["complete"]["keys"]:
        days[loc, tick // 86400].add((loc, tick))
    samples = {}
    with open_events(ROOT) as db:
        for loc, tick in sorted(keys, key=lambda key: ordering("role-audit", *key)):
            key = loc, tick
            rows = db.execute("SELECT event_id,ts,location,level,component,message FROM events "
                              "WHERE location=? AND ts>=? AND ts<? ORDER BY ts,event_id", (loc, tick - 1800, tick))
            window = prepare_window(loc, tick, [LogEvent(*row) for row in rows])
            row = cases.get(key) or complete.get(key)
            samples[key] = (window, dict(panel="case_control" if key in cases else "complete",
                                         eligible=row is not None, onset=row[2] if row else None,
                                         rule=sum(window.counts[0][1:]) >= 2))
    return samples, [group for group in days.values() if group <= keys]


def direct(window, invoke):
    payload = window.payload()
    allowed = [line["id"] for line in payload["logs"]]
    # A single role sees all supplied IDs, with no invented rank or evidence text.
    try:
        with tracing_context(enabled=False):
            output = Decision.model_validate(invoke(payload, allowed))
    except ValueError:
        return dict(status="invalid", stage="decision", rejection="schema")
    ids = output.evidence
    if len(ids) != len(set(ids)):
        reason = "duplicate_id"
    elif not set(ids) <= set(allowed):
        reason = "unknown_id"
    elif output.decision == "warn" and not ids:
        reason = "missing_evidence"
    else:
        return dict(status="valid", decision=output.decision, citations=len(ids))
    return dict(status="invalid", stage="decision", rejection=reason)


class RoleAudit:
    def __init__(self):
        self.info = LocalQwen().info
        self.model = ChatOllama(model=MODEL, base_url=BASE_URL,
                                 client_kwargs={"timeout": 120, "trust_env": False}, **SETTINGS)
        self.timing = {}
        self.graphs = {arm: build_graph(self.role(arm, Ranking, RANK_PROMPT, "rank"),
                                        self.role(arm, Decision, DECIDE_PROMPT, "decision"))
                       for arm in ARMS[:2]}

    def role(self, arm, schema, prompt, stage):
        structured = self.model.with_structured_output(schema, method="json_schema")

        def invoke(payload, allowed=None):
            messages = [("system", prompt), ("human", json.dumps(payload, ensure_ascii=False))]
            start = monotonic()
            try:
                if arm == "default":
                    return structured.invoke(messages)
                if allowed is None:
                    allowed = [line["id"] for line in payload["logs" if schema is Ranking else "ranking"]]
                answer = self.model.bind(format=citation_schema(schema, allowed)).invoke(messages)
                return schema.model_validate_json(answer.content)
            finally:
                self.timing[stage] = round(monotonic() - start, 4)
        return invoke

    def __call__(self, arm, window):
        self.timing = {}
        started = monotonic()
        try:
            if arm == "direct":
                prompt = DECIDE_PROMPT.replace("supplied ranked IDs", "IDs from the supplied logs")
                result = direct(window, self.role(arm, Decision, prompt, "decision"))
            else:
                result = run_graph(self.graphs[arm], {"window": window})
        except Exception as exc:
            result = dict(status="timeout" if "timeout" in type(exc).__name__.lower() else "unavailable",
                          error=type(exc).__name__)
        safe = {key: result[key] for key in ("status", "decision", "stage", "rejection", "error") if key in result}
        return dict(**safe, citations=result.get("citations", len(result.get("evidence", []))),
                    seconds=round(monotonic() - started, 4), roles=self.timing)


def metrics(keys, answers, samples):
    counts = Counter(planned=len(keys))
    times, reasons = defaultdict(list), Counter()
    for key in keys:
        _, info = samples[key]
        answer = answers.get(key, {}).get("result", {})
        status = answer.get("status", "skipped")
        counts[status] += 1
        if answer:
            times["total"].append(answer["seconds"])
            for role, seconds in answer["roles"].items():
                times[role].append(seconds)
        if status == "invalid":
            reasons[f"{answer.get('stage')}:{answer.get('rejection')}"] += 1
        if not info["eligible"]:
            continue
        counts["eligible"] += 1
        warn = status == "valid" and answer.get("decision") == "warn"
        counts["abstain"] += answer.get("decision") == "abstain"
        if status == "valid":
            counts["rule_disagreement"] += warn != info["rule"]
        onset = info["onset"]
        if onset is None:
            counts["controls"] += 1
            counts["control_warnings"] += warn
        elif onset - key[1] >= 60:
            counts["positives"] += 1
            counts["positive_hits"] += warn
            counts["timely_hits"] += warn and onset - key[1] - answer["seconds"] >= 60
    counts["attempted"] = len(keys) - counts["skipped"]
    counts["misses"] = counts["positives"] - counts["timely_hits"]
    return dict(counts={name: counts[name] for name in sorted(set(counts) | {
        "valid", "invalid", "timeout", "unavailable", "skipped", "abstain", "timely_hits", "control_warnings"
    })}, rejections=dict(reasons), timely_recall=counts["timely_hits"] / counts["positives"] if counts["positives"] else None,
                p50_p95_s={k: np.percentile(v, [50, 95]).tolist() for k, v in times.items()})


def compare(out, minutes):
    runner = RoleAudit()
    samples, days = panels()
    keys = list(samples)
    inputs = dict(code=sources("qwen_role_audit", "qwen_agents", "qwen_inputs", "qwen_benchmark"),
                  runtime=runner.info, hardware=platform.processor(), os=platform.platform(),
                  keys=[(k, seal(window.payload()), info) for k, (window, info) in samples.items()])
    if out.exists():
        verify(out, inputs)
        return read(out / "report.json")
    journal = out.with_name(out.name + "-checkpoints")
    journal.mkdir(parents=True, exist_ok=True)
    answers = {}
    for arm in ARMS:
        answers[arm] = read_checkpoint(journal / f"{arm}.jsonl", seal([arm, inputs]))
        for key, row in answers[arm].items():
            if key not in samples or row["input_hash"] != seal(samples[key][0].payload()):
                raise ValueError("Changed Qwen checkpoint input")
    deadline = monotonic() + minutes * 60
    for i, key in enumerate(keys):
        window = samples[key][0]
        for arm in ARMS[i % 3:] + ARMS[:i % 3]:
            if key in answers[arm] or monotonic() + 245 > deadline:
                continue
            answer = runner(arm, window)
            row = dict(location=key[0], tick=key[1], provenance=seal([arm, inputs]),
                       input_hash=seal(window.payload()), result=answer)
            with (journal / f"{arm}.jsonl").open("a", encoding="utf-8") as stream:
                stream.write(json.dumps(row) + "\n")
            answers[arm][key] = row
            print(i + 1, arm, answer["status"], answer["seconds"], flush=True)

    paired = set(keys).intersection(*(set(a) for a in answers.values()))
    results = {}
    for arm, arm_rows in answers.items():
        intact = [day for day in days if day <= paired]
        controls = sum(metrics(day, arm_rows, samples)["counts"]["control_warnings"] for day in intact)
        results[arm] = dict(all=metrics(keys, arm_rows, samples), paired=metrics(sorted(paired), arm_rows, samples),
                            complete_days=len(intact), control_warnings_per_intact_day=controls / len(intact) if intact else None,
                            **{p: metrics([k for k in keys if samples[k][1]["panel"] == p], arm_rows, samples)
                               for p in ("case_control", "complete")})
    baseline = results["default"]["paired"]["counts"]
    for arm, result in results.items():
        counts = result["paired"]["counts"]
        result["nominate_only"] = (arm != "default" and len(paired) == len(keys) and
                                   counts["valid"] >= 0.9 * len(keys) and
                                   counts["timely_hits"] >= baseline["timely_hits"] and
                                   counts["control_warnings"] <= baseline["control_warnings"])
    return publish(out, inputs, lambda _: dict(results=results, paired=len(paired), validation_only=True,
                   records={arm: list(data.values()) for arm, data in answers.items()}))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("command", choices=["compare"])
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--max-minutes", type=int, default=120)
    args = parser.parse_args()
    report = compare(args.out, args.max_minutes)
    print("Paired windows:", report["paired"])
