"""Held-out virtual-time comparison; never grants live authority."""

import argparse
from concurrent.futures import ProcessPoolExecutor
from threadpoolctl import threadpool_limits

from ops7.models import CANDIDATES
from ops7.rules import Condition, FAMILIES
from . import evidence, metrics, selection
from .replay import detector_inputs, simulate
from .truth import episodes
from .workloads import END, WARMUP, regenerate, study_path


def validation_inputs(root):
    return dict(fit=evidence.verify(root/"fit",selection.inputs(root)),
                code=evidence.code("lab7.metrics","lab7.evaluate","ops7.rules","ops7.incidents","ops7.notify"),
                bootstrap=dict(unit="workload",draws=1000,seed=42))


def detect_run(tape,run,truth,stress):
    states = {name:Condition() for name in FAMILIES}
    pages = {name:[] for name in FAMILIES}
    exposure = {name:0 for name in FAMILIES}
    stale_pages = 0
    for tick,view in detector_inputs(tape,run,stress):
        for name,(value,count) in view.items():
            d = states[name].update(name,tick,value,count)
            if tick<=WARMUP:
                continue
            if value is not None:
                exposure[name]+=5
            # Same initial-page/reminder contract as the live inbox, without human acknowledgements.
            if d["state"]=="confirmed" and (tick==d["confirmed"] or not pages[name] or tick-pages[name][-1]>=900):
                pages[name].append(tick)
                stale_pages += value is None
    if stale_pages:
        raise ValueError("Stale page")
    return {name:metrics.page_metrics([e for e in truth["episodes"] if e["family"]==name],
                                     pages[name],exposure[name]) for name in FAMILIES}


def one(record):
    if record["split"] not in ("test","shift"):
        raise ValueError("Expected held-out tape")
    tape = regenerate(record)
    run = simulate(tape)
    truth = episodes(run.attempts,run.jobs(),0,END)
    return [(selection.sample(tape,run,truth,stress),detect_run(tape,run,truth,stress)) for stress in (False,True)]


def summarize(rows,model,policy):
    group,pages = zip(*rows)
    selection.score_group(group,model)
    draws = metrics.indices([r["profile"] for r in group])
    detected = {name:metrics.aggregate([p[name] for p in pages],draws,.9) for name in FAMILIES}
    forecasts,hits = {},{}
    for name in CANDIDATES:
        locked = policy["eligible"].get(name,policy["diagnostic"][name])
        result,counts = metrics.forecasts(group,locked,draws)
        forecasts[name] = {**result,"diagnostic_only":name not in policy["eligible"]}
        hits[name] = counts
    for name in CANDIDATES:
        forecasts[name]["gain_vs_drain_95"] = metrics.interval(
            [a-b for a,b in zip(hits[name],hits["drain"])],[len(r["events"]) for r in group],draws)
    return detected,dict(comparisons=forecasts,quality=metrics.quality(group,model["rate"]))


def verdict(policy,reports):
    def passes(name):
        if name not in policy["eligible"]:
            return False
        for split in ("test","shift"):
            clean = reports[split]["comparisons"][name]
            stress = reports[split+"_stress"]["comparisons"][name]
            if clean["failures"] or clean["runs"]!=640 or stress["runs"]!=640:
                return False
            if stress["burden"] is None:
                if stress["emissions"]:
                    return False
            elif stress["burden"]>=1:
                return False
        return True
    name = policy["selected"]["method"]
    if name=="never":
        return selection.DISABLED,"no_selection"
    if passes(name):
        if name=="drain" or not passes("drain"):
            return policy["selected"],"virtual_only"
        gain = reports["test"]["comparisons"][name]["gain_vs_drain_95"]["bounds"]
        shifted = reports["shift"]["comparisons"]
        if gain and gain[0]>0 and shifted[name]["recall"]>=shifted["drain"]["recall"]:
            return policy["selected"],"virtual_gain"
    if passes("drain"):
        return policy["eligible"]["drain"],"prefer_drain"
    return selection.DISABLED,"holdout_gate_failed"


def evaluate(root):
    inputs = validation_inputs(root)
    def build(stage):
        fitted,model = selection.load(root)
        records = evidence.read(root/"protocol/report.json")["records"]
        detection,forecast = {},{}
        with ProcessPoolExecutor(max_workers=3) as workers:
            for split in ("test","shift"):
                tapes = [r for r in records if r["split"]==split]
                if len(tapes)!=640 or len({r["digest"] for r in tapes})!=640:
                    raise ValueError("Incomplete holdout")
                pairs = list(workers.map(one,tapes,chunksize=4))
                for i,suffix in enumerate(("","_stress")):
                    key = split+suffix
                    detection[key],forecast[key] = summarize([pair[i] for pair in pairs],model,fitted["policy"])
                del pairs
        chosen,reason = verdict(fitted["policy"],forecast)
        passed = {name:all(not detection[s][name]["failures"] and
                  (detection[s+"_stress"][name]["burden"] or 0)<1 for s in ("test","shift")) for name in FAMILIES}
        evidence.write(stage/"detection.json",dict(results=detection,passed=passed,clock="virtual"))
        evidence.write(stage/"forecast.json",dict(results=forecast,policy=chosen,reason=reason,clock="virtual"))
        return dict(holdouts=1280,stress_copies=1280,passed=passed,forecast=chosen,reason=reason,
                    runtime="pending",authority=False)
    with threadpool_limits(limits=1):
        return evidence.publish(root/"validation",inputs,build)


if __name__=="__main__":
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("command",choices=["run"])
    parser.add_argument("--study",required=True)
    print(evaluate(study_path(parser.parse_args().study)))
