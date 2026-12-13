"""Release report, never a command to enable a policy."""

import argparse
from concurrent.futures import ProcessPoolExecutor
import json

from threadpoolctl import threadpool_limits

from ops7.policy import qualification
from . import arms,effects,evidence,metrics,recovery,selection,trials
from .workloads import regenerate,study_path


def service_preserved(base,candidate):
    return (candidate["completed"]>=base["completed"]
            and all(candidate[k]<=base[k] for k in ("pending","errors","timeouts","delay_ms","delayed_s"))
            and candidate["restricted_ms_p50_p95"][1]<=base["restricted_ms_p50_p95"][1]*1.05)


def acceptable(base,candidate):
    bounds = candidate["early_95"]["bounds"]
    return bool(base["positive"]>=50 and bounds and bounds[0]>0 and not candidate["pairs"]["induced"]
                and candidate["duty"]<=.1 and service_preserved(base,candidate))


def decision(groups,eligible):
    if not eligible:
        return "not_eligible",None
    if set(groups)!={"main","shift"} or any(
            group["arms"]["passive"]["positive"]<50 or group["runs"]!=640 for group in groups.values()):
        return "insufficient_evidence",None
    passing = [name for name in ("fixed","feedback") if all(g["arms"][name]["passes"] for g in groups.values())]
    if not passing:
        return "failed",None
    if len(passing)==2 and all(g["comparisons"]["fixed"]["prefer_feedback"] for g in groups.values()):
        return "qualified_for_lab_review","feedback"
    return "qualified_for_lab_review",passing[0]


def compare(rows,eligible):
    draws = metrics.indices([r["profile"] for r in rows])
    summary = {name:effects.aggregate([r["arms"][name] for r in rows],draws) for name in arms.ARMS}
    for item in summary.values():
        item["passes"] = eligible and acceptable(summary["passive"],item)
    comparisons = {}
    for name in ("fixed","reactive"):
        agent,other = summary["feedback"],summary[name]
        pairs = [(r["arms"]["feedback"]["pair"],r["arms"][name]["pair"]) for r in rows]
        gain = metrics.interval([a["early_net"]-b["early_net"] for a,b in pairs],[1]*len(pairs),draws)
        net = metrics.interval([a["net"]-b["net"] for a,b in pairs],[1]*len(pairs),draws)
        lost = sum(b["kind"]=="early" and a["kind"]!="early" for a,b in pairs)
        cheaper = (other["cost_s"]>0 and agent["cost_s"]<=.9*other["cost_s"] and not lost
                   and service_preserved(other,agent) and agent["restricted_ms_p50_p95"][1]<=other["restricted_ms_p50_p95"][1])
        comparisons[name] = dict(early_gain=gain,net_gain=net,lost=lost,
                                 prefer_feedback=eligible and (gain["bounds"][0]>0 or cheaper))
    return dict(runs=len(rows),arms=summary,comparisons=comparisons)


def paired(record,gate,model,policy,mitigation=False):
    tape = regenerate(record)
    base = arms.run_arm(tape,"passive",gate)
    spans = effects.label(base.run)
    results = {}
    for name in (("passive","reactive") if mitigation else arms.ARMS):
        trial = base if name=="passive" else arms.run_arm(tape,name,gate,model,policy)
        same = trial.run==base.run
        if (not gate.eligible or name=="shadow") and (not same or trial.leases):
            raise ValueError("Inactive arm changed customer outcomes")
        item = effects.inspect_trial(tape,trial,base.run,spans)
        results[name] = item
        item["pair"] = effects.classify(results["passive"],item)
        if mitigation and name=="reactive":
            return recovery.followup(spans,spans if same else effects.label(trial.run),trial.leases)
    return dict(tape=tape.digest,split=record["split"],profile=record["profile"],arms=results)


def _batch(args):
    root,gate,records,mitigation = args
    policy = evidence.read(root/"validation/report.json")["forecast"]
    model = selection.load(root)[1] if gate.eligible else None
    with threadpool_limits(limits=1):
        return [paired(r,gate,model,policy,mitigation) for r in records]


def evaluate(root):
    inputs = trials.inputs(root)
    locked = evidence.verify(root/"trial-protocol",inputs)
    manifest = evidence.read(root/"trial-protocol/report.json")
    gate = qualification(root)
    if gate.digest!=inputs["policy"]:
        raise ValueError("Policy changed after freeze")

    def build(stage):
        groups,mitigation = {},{}
        with ProcessPoolExecutor(max_workers=3) as workers, \
             (stage/"pairs.jsonl").open("w",encoding="utf-8",newline="\n") as pairs, \
             (stage/"recovery.jsonl").open("w",encoding="utf-8",newline="\n") as recoveries:
            for cohort,records in manifest.items():
                for split in ("main","shift"):
                    selected = [r for r in records if r["split"]==split]
                    if len(selected)!=640:
                        raise ValueError("Incomplete paired trial")
                    chunks = [(root,gate,selected[i:i+16],cohort=="recovery") for i in range(0,len(selected),16)]
                    rows = [row for batch in workers.map(_batch,chunks) for row in batch]
                    if cohort=="prevention":
                        groups[split] = compare(rows,gate.eligible)
                        for row in rows:
                            for item in row["arms"].values():
                                for key in ("restricted","finished"):
                                    item[key+"_ms_p50_p95"] = effects.percentiles(item.pop(key))
                            pairs.write(json.dumps(row,sort_keys=True,separators=(",",":"))+"\n")
                    else:
                        draws = metrics.indices([r["profile"] for r in selected])
                        mitigation[split] = recovery.summarize(rows,draws,gate.eligible)
                        for record,row in zip(selected,rows,strict=True):
                            recoveries.write(json.dumps(dict(row,tape=record["digest"],split=split),sort_keys=True)+"\n")
        verdict,winner = decision(groups,gate.eligible)
        return dict(verdict=verdict,winner=winner,policy=gate.digest,reasons=gate.reasons,
                    control_code=inputs["control_code"],groups=groups,mitigation=mitigation,
                    prevention_runs=1280*len(arms.ARMS),recovery_runs=1280*2,enabled=False)
    return evidence.publish(root/"effects",{"trial_protocol":locked},build)


if __name__=="__main__":
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("command",choices=["evaluate"])
    parser.add_argument("--study",required=True)
    root=study_path(parser.parse_args().study)
    result=evaluate(root)
    print(result["verdict"],result["prevention_runs"],result["recovery_runs"],evidence.verify(root/"effects"))
