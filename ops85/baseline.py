"""Bounded minute aggregates and pre-update robust comparisons. No application fit."""

from collections import Counter
from math import ceil
from statistics import median

from ops84.extract import fingerprint
from .patterns import patterns

MIN_HISTORY = 8
MAX_HISTORY = 64
MAX_ROWS = 4096
MARGINS = {"duration_ms":25, "cpu_ratio":.08, "db_used":2, "db_wait_ms":10,
           "oldest_age_s":5, "queue_depth":5, "status":.02}


def group(service, start, count):
    return f"{service}:{start//21600 % 4}:{'low' if count < 60 else 'high'}"


def summarize(service, start, rows, reasons, required):
    flags = set(reasons)
    result = patterns(rows)
    if result.pop("overflow"):
        flags.add("pattern_capacity")
    if len(rows) < 20 or len({int((r["at"]-start)//15) for r in rows}) != 4:
        flags.add("sparse")
    values = {}
    for field in sorted(required-{"code"}):
        seen = [r for r in rows if field in r["fields"]]
        if len(seen) < 20 or len({int((r["at"]-start)//15) for r in seen}) != 4:
            flags.add("missing_"+field)
            continue
        samples = sorted(r["fields"][field] for r in seen)
        values[field] = (sum(v >= 500 for v in samples)/len(samples) if field == "status"
                         else samples[ceil(.95*len(samples))-1])
    if not values and not result["templates"]:
        flags.add("no_observations")
    return dict(**result, service=service, start=start, end=start+60, count=len(rows),
                group=group(service, start, len(rows)), values=values, exclusions=sorted(flags))


def compare(window, history):
    """Compare only to earlier, explicitly reviewed summaries from the same stratum."""
    if len(history) > MAX_HISTORY or any(
            item["group"] != window["group"] or item["end"] > window["start"] or item["exclusions"]
            for item in history):
        raise ValueError("Ineligible history")
    ready = len(history) >= MIN_HISTORY
    bands, deviations = {}, []
    for field, value in window["values"].items():
        sample = [h["values"][field] for h in history if field in h["values"]]
        if len(sample) < MIN_HISTORY:
            continue
        center = median(sample)
        mad = median(abs(x-center) for x in sample)
        limit = center+max(6*mad, .30*center, MARGINS[field])
        bands[field] = dict(median=center, mad=mad, upper=round(limit, 6), support=len(sample))
        if value > limit:
            deviations.append(field)
    novelty = {}
    for k in ("templates", "transitions"):
        known = Counter()
        for item in history:
            known.update(item[k])
        novelty[k] = sorted(set(window[k])-known.keys()) if ready else []
    alerts = [*deviations, *(k for k in novelty if novelty[k])]
    return dict(support=len(history), ready=ready, bands=bands, deviations=deviations, novelty=novelty,
                advisory=bool(alerts), authority=False)


def features(window, evaluation):
    """No free-text labels or event IDs. Only a comparable, observable feature vector."""
    return fingerprint([window["group"], sorted(evaluation["deviations"]),
                        sorted(window["templates"]), sorted(window["transitions"]),
                        sorted(window["breaches"]), sorted(window["signatures"])])
