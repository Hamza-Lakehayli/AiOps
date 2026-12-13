"""Controlled group removals. Preserve the original calibration panel and decision rule."""

import argparse
from concurrent.futures import ProcessPoolExecutor
from math import log
import pickle

from lab7 import evidence
from lab75 import fit,protocol as prior
from ops75 import forecast
from . import protocol
from .live import BASE,study

GROUPS={
    "dynamics":("velocity","acceleration","depth_change","age_change"),
    "margins":("deadline_margin","drain_s"),
    "trends":("service_trend","demand_trend"),
    "deviation":("age_mad",),
    "coverage":("worker_coverage","gateway_coverage"),
    "windows":tuple(name for name in forecast.NAMES if name.endswith(("_60","_300","_900"))),
}
REMOVALS=(*GROUPS,"clean_only","regular_only")


def inputs(root):
    return dict(protocol=evidence.verify(root/"protocol",protocol.inputs()),
                original=evidence.verify(BASE/"fit",fit.inputs(BASE)),
                code=evidence.code("lab751.ablation","ops75.forecast","lab75.fit","ops75.features"),
                groups=GROUPS,removals=REMOVALS,calibration="fixed independent panel",
                version=forecast.VERSION,authority=False)


def masked(data,variant):
    if data is None or variant not in GROUPS:
        return data
    # Set the column and its missingness indicator to constants across all partitions.
    return data | dict.fromkeys(GROUPS[variant],0.)


def variant_runs(runs,variant,partition):
    output=[]
    for run in runs:
        if run["split"]!=partition or partition not in ("train","calibration"):
            raise ValueError("Holdout training is forbidden")
        if partition=="train":
            if variant=="clean_only" and run["stress"]:
                continue
            if variant=="regular_only" and run["alternating"]:
                continue
        if variant in GROUPS:
            rows=[dict(features=masked(r["features"],variant),label=r["label"]) for r in run["rows"]]
            output.append(dict(seed=run["seed"],split=partition,rows=rows))
        else:
            output.append(run)
    return output


def matched_margin(bundle,policy):
    """An equivalent monotone raw cut is a negative control, not a second tuning pass."""
    calibrator=bundle["calibrator"]
    if policy["method"]!="probability" or calibrator is None or calibrator.coef_[0,0]<=0:
        return None
    p=policy["threshold"]
    cutoff=float((log(p/(1-p))-calibrator.intercept_[0])/calibrator.coef_[0,0])
    return dict(policy,method="boosting",threshold=cutoff)


def build_models(root):
    def build(stage):
        original,bundle=fit.load(BASE)
        policy=original["policy"]["selected"]
        if policy["method"]!="probability":
            raise ValueError("Study requires the original probability policy")
        records=prior.partition(BASE,{"train","calibration"})
        groups={"train":[],"calibration":[]}
        with ProcessPoolExecutor(max_workers=2,initializer=fit.low_priority) as pool:
            for record,pair in zip(records,pool.map(fit.development,records,chunksize=4),strict=True):
                for run in pair:
                    run["alternating"]=prior.Load(**record["recipe"]).alternating
                    groups[run["split"]].append(run)
        if len(groups["train"])!=480 or len(groups["calibration"])!=240:
            raise ValueError("Development inventory mismatch")
        models,inventory={},{}
        for variant in REMOVALS:
            train=variant_runs(groups["train"],variant,"train")
            cal=variant_runs(groups["calibration"],variant,"calibration")
            model=forecast.train(train,cal)
            enabled=model["calibrator"] is not None
            if enabled:
                models[variant]=model
            inventory[variant]=dict(training_seeds=len({r["seed"] for r in train}),
                training_copies=len(train),training_ticks=model.get("training_ticks"),
                calibration_positive_runs=model["positive_calibration_runs"],supported=enabled)
        path=stage/"variants.pkl"
        path.write_bytes(pickle.dumps(models,protocol=5))
        probe=next(r["features"] for r in groups["calibration"][0]["rows"] if r["features"])
        parity={k:forecast.score(model,[masked(probe,k)])[0]["probability"] for k,model in models.items()}
        return dict(policy=policy,matched_margin=matched_margin(bundle,policy),models=inventory,
                    digest=evidence.digest(path),probe=probe,parity=parity,authority=False)
    report=evidence.publish(root/"ablation",inputs(root),build)
    load(root)
    return report


def load(root):
    evidence.verify(root/"ablation",inputs(root))
    report=evidence.read(root/"ablation/report.json")
    path=root/"ablation/variants.pkl"
    if evidence.digest(path)!=report["digest"]:
        raise ValueError("Unrecognized variants")
    models=pickle.loads(path.read_bytes())
    for name,model in models.items():
        value=forecast.score(model,[masked(report["probe"],name)])[0]["probability"]
        if abs(value-report["parity"][name])>1e-6:
            raise ValueError("Prediction drift on reload")
    return report,models


if __name__=="__main__":
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("command",choices=["fit"])
    parser.add_argument("--study",required=True)
    root=study(parser.parse_args().study)
    report=build_models(root)
    print(report["models"],evidence.verify(root/"ablation"))
