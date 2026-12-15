"""Recompute aggregate indicators without loading models, schedules or telemetry."""

from hashlib import sha256
import json
from math import isfinite

from lab7 import evidence
from ops7.profile import ROOT


REPORTS = ROOT/"docs/evidence"
SOURCES = {
    "v75-reliability01":"a602b3559bc8c66f5ea2c8c7c1390d331f2df1defea1961286da2acd123a06b6",
    "v85-learning01":"97e419ff93f73fafb94ccd95663e80773ddbdfdc9034cec3ea24450b31f93da7",
    "v82-diagnosis01":"a3fe815122c69d9bf9e5c9419deec356b7e3584b281cd9cca4aed39271a7424f",
    "v9-reserve01":"fe44528998351805e1b79dc6efd68ab171bf78c92541aff4be54825aeb00e440",
}
SEALS = {
    "v75-reliability01":("v75/reliability01/evaluation","3b4e26ee56255427c80fd519a63b1871311bf16314f9e0bd66581ae4eaa2b6bd"),
    "v82-diagnosis01":("v82/diagnosis01/release_nvidia","189e09822637346a8a0e9887aebee57972499840101883ae561fb19c2221e670"),
    "v9-reserve01":("v9/reserve01/release","61762c939ac957542ff6ba8387b10904cd817c1e8421896ff456d412915fdefb"),
}


def load(folder=REPORTS,verify_originals=False):
    reports = {}
    for name,digest in SOURCES.items():
        raw = (folder/(name+".json")).read_bytes()
        if sha256(raw).hexdigest()!=digest:
            raise ValueError("Modified source: "+name)
        report = json.loads(raw)
        json.dumps(report,allow_nan=False)
        if verify_originals and name in SEALS:
            path,seal = SEALS[name]
            source = ROOT/"artifacts"/path
            if evidence.verify(source)!=seal or evidence.read(source/"report.json")!=report:
                raise ValueError("Original seal mismatch: "+name)
        reports[name] = report
    return reports


def count(*values):
    if any(type(v)!=int or v<0 for v in values):
        raise ValueError("Invalid count")


def scores(hits,total,emissions):
    count(hits,total,emissions)
    if not total or hits>min(total,emissions):
        raise ValueError("Inconsistent denominators")
    return dict(hits=hits,total=total,emissions=emissions,recall=hits/total,
                precision=hits/emissions if emissions else None,f1=2*hits/(total+emissions))


def calculate(reports):
    cards = []
    def record(source,task,group,variant,unit,metrics):
        decision = reports[source]["decision"]
        if isinstance(decision,dict):
            decision = decision["offline"]
        if any(v is not None and (type(v) not in (int,float) or not isfinite(v) or v<0)
               for v in metrics.values()):
            raise ValueError("Invalid measurement")
        cards.append(dict(source=source,task=task,group=group,variant=variant,unit=unit,
                          source_sha256=SOURCES[source],source_seal=SEALS.get(source,(None,None))[1],
                          decision=decision,metrics=metrics,inference_cost_usd=None,authority=False))

    source = "v85-learning01"
    for group in ("dispatch","renderer"):
        r = reports[source]["results"][group]
        pos,neg,n = r["positive"],r["negative"],r["windows"]
        count(pos,neg,n)
        if not neg or pos+neg!=r["eligible"] or pos+neg>n:
            raise ValueError("Invalid coverage")
        for variant in ("cold","adaptive"):
            a = r[variant]
            tp,fp = a["hits"],a["false_minutes"]
            count(tp,fp)
            if fp>neg:
                raise ValueError("Invalid controls")
            metrics = scores(tp,pos,tp+fp)
            metrics.update(false_positive=fp,true_negative=neg-fp,false_negative=pos-tp,
                           accuracy=(tp+neg-fp)/(pos+neg),specificity=(neg-fp)/neg,
                           eligible=pos+neg,windows=n,coverage=(pos+neg)/n,median_delay_s=a["median_delay_s"])
            record(source,"detection",group,variant,"minute",metrics)

    source = "v75-reliability01"
    for group in ("test","shift","test_stress","shift_stress"):
        for variant in ("v7","v75"):
            a = reports[source]["results"][group]["forecast"][variant]
            metrics = scores(a["counts"].get("useful",0),a["episodes"],a["emissions"])
            count(a["opportunities"],a["missed"],*a["counts"].values())
            if (sum(a["counts"].values())!=a["emissions"] or a["missed"]+metrics["hits"]!=a["episodes"]
                    or not metrics["hits"]<=a["opportunities"]<=a["episodes"]):
                raise ValueError("Invalid forecast inventory")
            metrics.update(opportunities=a["opportunities"],missed=a["missed"],
                           median_lead_s=a["p50_p95_seconds"][0] if a["p50_p95_seconds"] else None,
                           non_useful_per_day=a["burden"])
            record(source,"prediction",group,variant,"episode",metrics)

    source = "v82-diagnosis01"
    comparison = reports[source]["synthetic"]["comparison"]
    for variant in ("baseline","model","with_fallback"):
        a = comparison[variant]
        m = {k:a["counts"][k] for k in ("answered","abstained","unavailable","attributable",
                                        "controls","false_diagnosis","top1","top3")}
        count(a["cases"],*m.values())
        if (not m["attributable"] or m["answered"]+m["abstained"]+m["unavailable"]!=a["cases"]
                or m["attributable"]+m["controls"]!=a["cases"]
                or not m["top1"]<=m["top3"]<=min(m["answered"],m["attributable"])):
            raise ValueError("Invalid diagnoses")
        m.update(cases=a["cases"],coverage=m["answered"]/a["cases"],
                 top1_rate=m["top1"]/m["attributable"],top3_rate=m["top3"]/m["attributable"])
        if variant=="model":
            m.update(model_p95_s=comparison["model_p95_s"],**comparison["status"])
        record(source,"diagnosis","synthetic",variant,"case",m)

    source = "v9-reserve01"
    for group in ("progressive","progressive_impaired","shock","shock_impaired"):
        r = reports[source]["regimes"][group]
        for variant in ("passive","feedback","challenger"):
            a = r["arms"][variant]
            metrics = dict(pairs=r["pairs"],passive_episodes=r["positive"],prevented=a["prevented"],
                           extra=a["extra"],late=a["late"],completed=a["completed"],starts=a["starts"],
                           setup_s=a["setup"],consumer_s=a["cost"])
            count(*metrics.values())
            if not 0<r["positive"]<=r["pairs"] or a["prevented"]>r["positive"] or a["late"]>a["completed"]:
                raise ValueError("Invalid paired outcomes")
            metrics["prevented_rate"] = a["prevented"]/r["positive"]
            record(source,"prevention",group,variant,"paired_workload",metrics)
    return dict(schema=1,authority=False,promotion=False,cards=cards)
