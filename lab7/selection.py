"""Train, calibrate and preselect one forecast using development workloads only."""

import argparse
from collections import Counter
import pickle

import numpy as np
from threadpoolctl import threadpool_limits

from ops7.models import CANDIDATES, VERSION, fit_candidates, load_verified, predict
from . import evidence
from .replay import simulate, snapshots
from .truth import episodes
from .workloads import END, WARMUP, protocol_inputs, regenerate, study_path

GRID = (.90,.95,.975,.99,.995,.999,1.)
DISABLED = dict(method="never",threshold=None,persistence=1)


def inputs(root):
    return dict(protocol=evidence.verify(root/"protocol",protocol_inputs()),version=VERSION,
                grid=GRID,cooldown=300,code=evidence.code("lab7.selection","ops7.models","ops7.signals","ops7.windows"))


def next_event(tick, spans):
    for event in spans:
        if tick<event["onset"]:
            return event["onset"]
        if event["recovered"] is None or tick<event["recovered"]:
            return "active"
    return None


def label(tick, spans):
    onset = next_event(tick,spans)
    if onset=="active" or tick+660>END:
        return None
    return int(onset is not None and 300<=onset-tick<=600)


def sample(tape,run,truth,stress=False):
    events = [e for e in truth["episodes"] if e["family"]=="fulfilment_delay"]
    rows = snapshots(tape,run,stress)
    for row in rows:
        row["label"] = label(row["tick"],events)
    return dict(seed=tape.recipe.seed, split=tape.recipe.split, profile=tape.recipe.profile,
                rows=rows,events=events)


def score_group(group,model):
    rows = [r for run in group for r in run["rows"]]
    for row,result in zip(rows,predict(model,[r["features"] for r in rows]),strict=True):
        row["scores"] = result


class Notifications:
    def __init__(self,policy):
        self.policy = policy
        self.last = self.previous = None
        self.streak = 0

    def emit(self,tick,scores,publication):
        value = scores.get(self.policy["method"])
        threshold = self.policy["threshold"]
        if self.previous is not None and tick<=self.previous:
            raise ValueError("Non-monotone forecast")
        if self.previous!=tick-60:
            self.streak = 0
        self.previous = tick
        if (value is None or threshold is None or not np.isfinite(value) or value<threshold
                or not tick<=publication<=tick+10):
            self.streak = 0
            return False
        self.streak += 1
        if self.streak<self.policy["persistence"] or (self.last is not None and publication-self.last<300):
            return False
        self.last = publication
        return True


def match(publications,spans,end=END):
    counts = Counter()
    matched = set()
    leads = []
    for t in publications:
        onset = next_event(t,spans)
        if onset=="active":
            counts["ongoing"]+=1
        elif onset is None or onset-t>600:
            counts["unmatched" if t+660<=end else "censored"]+=1
        elif onset in matched:
            counts["repeated"]+=1
        elif onset-t<300:
            counts["late"]+=1
        else:
            matched.add(onset)
            leads.append(onset-t)
            counts["useful"]+=1
    return counts,leads


def measure(run,policy):
    notices = Notifications(policy)
    emitted = [r["tick"] for r in run["rows"] if notices.emit(r["tick"],r["scores"],r["tick"])]
    counts,leads = match(emitted,run["events"])
    return counts,leads


def summarize(counts,total,days):
    volume = counts.total()-counts["censored"]
    burden = volume-counts["useful"]
    return dict(episodes=total, useful=counts["useful"], emissions=counts.total(),
                counts=dict(counts),days=days,burden=burden/days if days else None,
                pessimistic_burden=(burden+counts["censored"])/days if days else None,
                precision=counts["useful"]/volume if volume else None,
                recall=counts["useful"]/total if total else None)


def select(group):
    if any(r["split"]!="selection" for r in group):
        raise ValueError("Selection partition required")
    total = sum(len(r["events"]) for r in group)
    days = len(group)*(END-WARMUP)/86400
    trials = []
    for name in CANDIDATES:
        scores = [r["scores"][name] for run in group for r in run["rows"] if r["scores"][name] is not None]
        for threshold in sorted(set(np.quantile(scores,GRID).tolist()) if scores else []):
            for k in (1,2):
                policy = dict(method=name,threshold=threshold,persistence=k)
                counts = Counter()
                for run in group:
                    counts.update(measure(run,policy)[0])
                trials.append(dict(policy=policy,metrics=summarize(counts,total,days)))

    def order(trial):
        p,m = trial["policy"],trial["metrics"]
        return -m["useful"],m["emissions"],CANDIDATES.index(p["method"]),-p["threshold"],p["persistence"]

    good = [t for t in trials if t["metrics"]["useful"] and t["metrics"]["precision"]>=.85
            and t["metrics"]["burden"]<1]
    eligible,diagnostic = {},{}
    for name in CANDIDATES:
        choices = [t for t in good if t["policy"]["method"]==name]
        if choices:
            eligible[name] = min(choices,key=order)["policy"]
        candidates = [t for t in trials if t["policy"]["method"]==name]
        diagnostic[name] = min(candidates,key=order)["policy"] if candidates else DISABLED
    selected = min(good,key=order)["policy"] if good else DISABLED
    return dict(selected=selected,eligible=eligible,diagnostic=diagnostic,thresholds=trials,
                never=summarize(Counter(),total,days))


def load(root):
    evidence.verify(root/"fit",inputs(root))
    report = evidence.read(root/"fit/report.json")
    return report,load_verified(root/"fit/models.pkl",report["model_digest"])


def freeze(root):
    def build(stage):
        groups = {name:[] for name in ("train","calibration","selection")}
        for record in evidence.read(root/"protocol/report.json")["records"]:
            if record["split"] not in groups:
                continue
            tape = regenerate(record)
            run = simulate(tape)
            truth = episodes(run.attempts,run.jobs(),0,END)
            groups[record["split"]].append(sample(tape,run,truth))
        sizes = {k:len(v) for k,v in groups.items()}
        if sizes!={"train":240,"calibration":120,"selection":160}:
            raise ValueError("Incomplete development cohort")
        model = fit_candidates(groups["train"],groups["calibration"])
        score_group(groups["selection"],model)
        policy = select(groups["selection"])
        path = stage/"models.pkl"
        path.write_bytes(pickle.dumps(model,protocol=5))
        return dict(sizes=sizes,policy=policy,model_digest=evidence.digest(path),authority=False,
                    metadata={k:v for k,v in model.items() if k not in ("models","calibrators","fill")})
    with threadpool_limits(limits=1):
        report = evidence.publish(root/"fit",inputs(root),build)
        load(root)
    return report


if __name__=="__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("command",choices=["freeze"])
    parser.add_argument("--study",required=True)
    report = freeze(study_path(parser.parse_args().study))
    print(report["sizes"],report["policy"]["selected"],report["metadata"]["calibration_positive_runs"])
