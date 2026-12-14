"""Reconstruct cited V8.4 alerts without sending controller labels to either monitor."""

import argparse
import json

from lab7 import evidence
from ops84.stream import Monitor
from . import score, study


def replay(policy, samples, start):
    monitor = Monitor(policy)
    alerts = {}
    peaks = {}
    for event in score.events(policy, samples):
        service = event["service"]
        report = monitor.ingest(event, event["at"])
        if report["status"] == "rejected":
            raise ValueError("Refused measurement")
        for item in report["evidence"].values():
            key = service+"."+item["metric"]
            peaks[key] = max(peaks.get(key, 0), item["observed"])
        if service in alerts or report["status"] not in ("symptom", "suspected", "conflicting"):
            continue
        checks = []
        for ref, item in report["evidence"].items():
            if not item["breach"]:
                continue
            sources = [report["citations"][key] for key in item["documents"]]
            checks.append(dict(measurement=ref, metric=item["metric"], observed=item["observed"],
                               threshold=item["threshold"], comparator=item["comparator"],
                               sources=[dict(file=s["file"], locator=s["locator"], statement=s["statement"])
                                        for s in sources]))
        if not checks or report["authority"]:
            raise ValueError("Uncited or authorized intervention")
        alerts[service] = dict(offset_s=round(event["at"]-start, 4), checks=checks,
                               mechanism=report["possible_mechanism"], next_checks=[
                                   a["instruction"] for a in report["next_checks"]])
    return dict(alerts=alerts, peaks=peaks, authority=False)


def inspect(root):
    result = study.verify(root)
    policy = evidence.read(root/"protocol/report.json")["policy"]
    data = evidence.read(root/"collection/observations.json")
    windows = [data[1], *data[11:-1]]
    episodes = [result["initial"], *result["test"]]
    summaries = []
    for window, scored in zip(windows, episodes, strict=True):
        report = replay(policy, window["samples"], window["start"])
        onset = window["samples"][2]["issued"]-window["start"]
        ordered = sorted(report["alerts"], key=lambda k:(report["alerts"][k]["offset_s"], k))
        if ordered != scored["cold"]["order"]:
            raise ValueError("Inconsistent alert sequence")
        target = scored["target"]
        early = [service for service in ordered if report["alerts"][service]["offset_s"] < onset]
        if target in ordered:
            delay = report["alerts"][target]["offset_s"]-onset
            if abs(delay-scored["cold"]["delay_s"]) > .00011:
                raise ValueError("Changed observation delay")
        summaries.append(dict(**report, minute=window["index"]+1, treatment=scored["treatment"],
                              target=target, control=scored["control"], pre_existing=early,
                              added_by_learning=[k for k in scored["combined"]["order"] if k not in ordered]))
    return summaries


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--study", required=True)
    parser.add_argument("--minute", type=int, choices=[1, *range(11, 19)])
    args = parser.parse_args()
    reports = inspect(study.study(args.study))
    print(json.dumps([r for r in reports if args.minute is None or r["minute"] == args.minute],
                     indent=2, allow_nan=False))
