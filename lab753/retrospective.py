"""Optional regression check on V7.5.2 misses. Never contributes to qualification."""

from collections import Counter
import json

from lab7 import evidence, truth
from lab7.replay import simulate
from lab75 import fit, telemetry
from lab752 import evaluate as old, protocol
from ops7.rules import FAMILIES
from .evaluate import DELAY, merge, observe


def replay(root):
    seal = evidence.verify(root/"evaluation", old.inputs(root))
    manifest = {r["key"]:r for r in protocol.records()}
    cases, counts = Counter(), Counter()
    seconds = []
    with (root/"evaluation/paired.jsonl").open(encoding="utf8") as stream:
        for line in stream:
            row = json.loads(line)
            pair = row["detection"][DELAY]
            hits = [pair[k]["counts"].get("useful", 0) for k in ("v751", "v752")]
            if not row["stress"] or hits[0] <= hits[1]:
                continue
            tape = protocol.tape(manifest[row["key"]])
            run = simulate(tape)
            episodes = truth.episodes(run.attempts, run.jobs(), 0, run.end)["episodes"]
            spans = {f:[s for s in episodes if s["family"] == f] for f in FAMILIES}
            raw = telemetry.collect(run)
            rows, _ = telemetry.deliver(raw, tape.recipe, True)
            reference, _, _ = observe(rows, ["transport" if b.worker else "blind" for b in rows], spans)
            if reference["detection"][DELAY] != pair["v752"]:
                raise ValueError("Historical miss not reproduced")
            merged, sources = merge(raw, rows, True, tape.recipe.seed)
            current, _, _ = observe(merged, sources, spans, {})
            result = current["detection"][DELAY]
            cases[tape.recipe.split] += 1
            counts.update(result["counts"])
            seconds.extend(result["seconds"])
    return dict(reference=seal, cases=cases, counts=counts, seconds=sorted(seconds), qualification=False)


if __name__ == "__main__":
    fit.low_priority()
    print(json.dumps(replay(protocol.study("adaptive01"))))
