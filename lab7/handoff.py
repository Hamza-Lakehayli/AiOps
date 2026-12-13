"""Reconcile a pilot study, then package only the portable operator surface."""

import argparse
import hashlib
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from zipfile import ZipFile,ZIP_DEFLATED

from fastapi.testclient import TestClient

from ops7 import api,incidents,store
from ops7.profile import ROOT,Profile,digest
from . import drill,evaluate,evidence,selection,soak,trials,workloads

STAGES = ("protocol","fit","validation","soak","trial-protocol","effects","drill")
DOCS = ("docs/v7-observe.md","docs/v7-integration.md","docs/v7-operations.md",
        "SPEC-v7.md","requirements.txt","infra/compose.ops7.yml")


def verify_chain(root):
    hashes = {}
    for stage,inputs in (
        ("protocol",workloads.protocol_inputs()),
        ("fit",selection.inputs(root)),
        ("validation",evaluate.validation_inputs(root)),
        ("soak",soak.inputs(root)),
        ("trial-protocol",trials.inputs(root)),
        ("effects",{"trial_protocol":evidence.verify(root/"trial-protocol")}),
        ("drill",drill.inputs(root)),
    ):
        hashes[stage] = evidence.verify(root/stage,inputs)
    return hashes


def baseline():
    from logml.detection_audit import verify_baseline
    from logml.v6_evidence import verify
    verify_baseline()
    studies = ("audit","bgl-profile","bgl-fit","bgl-test","worker-fit","worker-test","mechanics",
               "prevention-protocol","prevention","rehearsal","publication-audit","qwen","advisor")
    seals = [ROOT/"artifacts/v6"/name/"seal.json" for name in studies]
    return {p.parent.name:verify(p.parent) for p in seals}


def access_check():
    with TemporaryDirectory() as temp:
        home = Path(temp)
        registry = {"credentials":{name:digest("check-"+name) for name in ("viewer","operator","source-orders")}}
        evidence.write(home/"registry.json",registry)
        app = api.create_app(profile=Profile(home,home,"unused","observe"))
        with store.connect(app.state.path,write=True) as db:
            case = incidents.reduce_incident(db,"pilot/lab","checkout",
                         dict(family="checkout_errors",state="confirmed",tick=30,onset=0),30)
        with TestClient(app,base_url="http://127.0.0.1:8770") as web:
            checks = []
            for name in ("viewer","operator","source-orders"):
                headers = {"Authorization":"Bearer check-"+name}
                checks.append(web.get("/v1/incidents",headers=headers).status_code)
                checks.append(web.post("/v1/incidents/"+case["id"]+"/transition",headers=headers,
                              json={"revision":1,"idempotency_key":"verify-key","state":"acknowledged"}).status_code)
            if checks!=[200,403,200,200,403,403] or web.get("/v1/services").status_code!=401:
                raise ValueError("Operator scope regression")
    return "verified"


def verdict(root):
    hashes = verify_chain(root)
    data = {stage:evidence.read(root/stage/"report.json") for stage in STAGES}
    validation,live,effects,drill_result = (data[k] for k in ("validation","soak","effects","drill"))
    if (validation["holdouts"]!=1280 or validation["stress_copies"]!=1280
            or effects["prevention_runs"]!=6400 or effects["recovery_runs"]!=2560
            or effects["enabled"] or not drill_result["passed"] or not drill_result["rotated"]
            or drill_result["restore_mode"]!="observe" or drill_result["accepted"]!=drill_result["projected"]
            or drill_result["recovery_s"]>120 or not live["reconciled"]):
        raise ValueError("Incomplete or inconsistent release evidence")
    for name in ("pairs","recovery"):
        with (root/"effects"/(name+".jsonl")).open(encoding="utf-8") as stream:
            rows = [json.loads(line) for line in stream]
        cohort = "prevention" if name=="pairs" else "recovery"
        expected = {r["digest"] for r in data["trial-protocol"][cohort]}
        if len(rows)!=1280 or {r["tape"] for r in rows}!=expected:
            raise ValueError("Unpaired cohort")
        if name=="pairs" and effects["verdict"]=="not_eligible":
            if any(len(r["arms"])!=5 or any(a["starts"] or a["cost_s"] or a["pair"]["net"]
                                           for a in r["arms"].values()) for r in rows):
                raise ValueError("Action under negative qualification")
    return dict(software=access_check(),detection={k:bool(v and live["families"][k]["passed"])
                for k,v in validation["passed"].items()},forecast=validation["forecast"],
                prevention=effects["verdict"],recovery={"outage_s":drill_result["recovery_s"],
                "restored":"observe","mitigation":effects["mitigation"]},
                external_pilot="requires_owner_review",live_integrity=live["integrity"],
                live_coverage=live["usable_fraction"],evidence=hashes)


def sources():
    files = [ROOT/p for p in DOCS]
    for name in ("lab7","shop","ops7","tests/v7"):
        files.extend((ROOT/name).glob("*.py"))
    files.extend((ROOT/"ops7/static").glob("console.*"))
    files.append(ROOT/"ops7/static/index.html")
    return sorted(files)


def package(root,report):
    """No model pickle, generated key, raw database, fault tape or private study copied."""
    files = sources()
    items = {f.relative_to(ROOT).as_posix():f.read_bytes() for f in files}
    for path in ("validation/detection.json","validation/forecast.json","validation/report.json",
                 "soak/report.json","effects/report.json","drill/report.json"):
        items["reports/"+path] = (root/path).read_bytes()
    items["reports/index.json"] = store.encode(report)
    checksums = {k:hashlib.sha256(v).hexdigest() for k,v in items.items()}
    items["SHA256.json"] = store.encode(checksums)
    folder = root/"handoff"
    def build(stage):
        with ZipFile(stage/"AiOps-V7-lab.zip","x",compression=ZIP_DEFLATED) as archive:
            for name,raw in sorted(items.items()):
                archive.writestr(name,raw)
        return dict(**report,archive=evidence.digest(stage/"AiOps-V7-lab.zip"),files=len(items))
    result = evidence.publish(folder,{"files":checksums},build)
    with ZipFile(folder/"AiOps-V7-lab.zip") as archive:
        if set(archive.namelist())!=set(items) or any(archive.read(k)!=v for k,v in items.items()):
            raise ValueError("Archive differs from verified source")
    return result


def verify_extraction(folder):
    manifest = evidence.read(folder/"SHA256.json")
    for key,expected in manifest.items():
        path = (folder/key).resolve()
        if not path.is_relative_to(folder.resolve()) or path.is_symlink() or evidence.digest(path)!=expected:
            raise ValueError("Incorrect release file")
    return dict(verified=len(manifest),mode="observe")


if __name__=="__main__":
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("command",choices=["verify","check-extraction"])
    parser.add_argument("--study",default="pilot01")
    args=parser.parse_args()
    if args.command=="check-extraction":
        print(json.dumps(verify_extraction(ROOT)))
    else:
        root=workloads.study_path(args.study)
        result = verdict(root)
        result["academic_seals"] = baseline()
        print(json.dumps(package(root,result),sort_keys=True))
