"""V9.1.4: new paired inputs only. The previous holdout is read-only evidence."""

import argparse
from hashlib import sha256
import json
from pathlib import Path
from tempfile import TemporaryDirectory

from lab_thesis.run import OUTPUT,exercise,write
from .evaluate import PROFILES,observe,score,summarize,tape


ROOT = OUTPUT/"v914"
OLD = OUTPUT/"campaign-b5c67099ebfd482c9d57cce7ac6f06b0"
SEAL = "902bae0d4b53513c4cc2ad3df9e97ff70e3129874fd50ce5778dad564a46e87a"
TRIALS = (("queue",7140),("scratch",7143),("queue",7141),
          ("scratch",7144),("queue",7142),("healthy",7145))
EVIDENCE = Path("docs/evidence/v914-reliability.json")
FIRST = OUTPUT/"v914-warnings.json"
WARNINGS = OUTPUT/"v914-followup.json"


def audit():
    """Match stored keys without assuming that error code 1 identifies a mechanism."""
    raw = (OLD/"summary.json").read_bytes()
    if sha256(raw).hexdigest()!=SEAL:
        raise ValueError("Original campaign changed")
    items = []
    for trial in json.loads(raw)["rows"]:
        if (trial["family"],trial["seed"]) not in (("queue",5104),("queue",5105),("scratch",5101),("scratch",5102)):
            continue
        record = json.loads((OLD/trial["attempt"]/"witness.json").read_bytes())
        for index,arm in enumerate(record["records"]):
            def keys(stage):
                return {r["receipt"]["request_key"] for r in arm["receipts"] if r["receipt"]["stage"]==stage}
            accepted,done = keys("accepted"),keys("completed")
            orders = {r["key"] for r in arm["responses"] if r["status"]==201}
            items.append(dict(family=trial["family"],seed=trial["seed"],protected=index==trial["slot"],
                              accepted=len(accepted),http_mismatch=len(orders^accepted),
                              unavailable=sum(r["status"]==503 for r in arm["responses"]),
                              unfinished=len(accepted-done),orphan_reports=len(arm["outputs"].keys()-done),
                              orphan_completions=len(done-arm["outputs"].keys()),
                              exit_code=arm["exit_code"],oom=arm["oom"],enospc=arm["enospc"]))
    return items


def warnings():
    report = {}
    digest = sha256()
    with TemporaryDirectory() as tmp:
        for profile in PROFILES:
            groups = {"previous":{"watch":[],"proposal":[]},"candidate":{"watch":[],"proposal":[]}}
            for seed in range(7200,7220):
                rows = tape(profile,seed)
                digest.update(json.dumps([profile,seed,rows]).encode())
                for name,stages in groups.items():
                    observations = observe(rows,Path(tmp)/f"{profile}-{seed}-{name}",repeat_filter=name=="candidate")
                    for stage,scores in stages.items():
                        scores.append(score(rows,observations[stage]))
            report[profile] = {name:{stage:summarize(scores) for stage,scores in stages.items()}
                               for name,stages in groups.items()}
        clean = observe(tape("gradual"),Path(tmp)/"clean",repeat_filter=True)
    return dict(inputs=digest.hexdigest(),profiles=report,first_watch_s=clean["watch"][0][0] if clean["watch"] else None)


def checks(rows,forecast):
    if [(r["family"],r["seed"]) for r in rows]!=list(TRIALS):
        return "hold"
    for r in rows:
        result = r.get("score")
        if not result or r.get("invalid") or result["failed_action"]:
            return "hold"
        if r["family"]=="queue" and result["result"]!="fewer_late":
            return "hold"
        if r["family"]=="scratch" and result["result"]!="prevented":
            return "hold"
        if r["family"]=="healthy" and (result["action"] or any(result[k]["offered"]!=result[k]["completed"]
                                                               for k in ("control","protected"))):
            return "hold"
    if forecast["first_watch_s"]!=10:
        return "hold"
    ramp = forecast["profiles"]["gradual"]
    if ramp["candidate"]["proposal"]["hits"]<ramp["previous"]["proposal"]["hits"]:
        return "hold"
    for profile,metric in (("gradual","duplicates"),("plateau","false")):
        group = forecast["profiles"][profile]
        if group["candidate"]["watch"][metric]>=group["previous"]["watch"][metric]:
            return "hold"
    return "limited_lab_pass"


def live():
    ROOT.mkdir(parents=True,exist_ok=False)
    write(ROOT/"schedule.json",TRIALS)
    for index,(family,seed) in enumerate(TRIALS):
        # Alternate the protected lane within each family.
        slot = sum(f==family for f,_ in TRIALS[:index])%2
        row = exercise(family,seed,ROOT/str(seed),slot)
        print(family,seed,row.get("invalid") or row["score"]["result"],flush=True)
        if row.get("invalid")=="isolation":
            break


def report():
    forecast = json.loads(WARNINGS.read_bytes())
    trials = []
    for family,seed in TRIALS:
        directory = ROOT/str(seed)
        result = directory/"result.json"
        if not result.is_file():
            trials.append(dict(family=family,seed=seed,invalid="not_observed"))
            continue
        row = json.loads(result.read_bytes())
        if (row["family"],row["seed"])!=(family,seed):
            raise ValueError("Trial mismatch")
        item = dict(family=family,seed=seed)
        if "score" in row:
            item["score"] = row["score"]
        else:
            item["invalid"] = row["invalid"]
        path = directory/"witness.json"
        if path.is_file():
            witness = json.loads(path.read_bytes())
            if witness["run"]!=row["uid"]:
                raise ValueError("Unmatched witness")
            item["history"] = witness["history"]
            item["signals"] = {k:witness["warnings"][i] for k,i in
                               (("protected",row["slot"]),("control",1-row["slot"]))}
            item["digest"] = sha256(path.read_bytes()).hexdigest()
        else:
            item["invalid"] = "missing_witness"
        trials.append(item)
    return dict(original=SEAL,audit=audit(),first_filter=json.loads(FIRST.read_bytes()),
                warnings=forecast,trials=trials,decision=checks(trials,forecast),authority=False)


if __name__=="__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("command",choices=["audit","warnings","live","publish","verify"])
    args = parser.parse_args()
    if args.command=="audit":
        print(json.dumps(audit()))
    elif args.command=="warnings":
        # This directory is independent of the single-use live schedule.
        data = warnings()
        OUTPUT.mkdir(parents=True,exist_ok=True)
        write(WARNINGS,data)
        print(data["inputs"])
    elif args.command=="live":
        live()
    else:
        data = report()
        if args.command=="publish":
            write(EVIDENCE,data)
        elif data!=json.loads(EVIDENCE.read_bytes()):
            raise ValueError("Changed campaign evidence")
        print(data["decision"],len(data["trials"]))
