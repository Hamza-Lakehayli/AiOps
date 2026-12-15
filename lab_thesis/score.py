"""Score paired trials from supervisor evidence, never from dashboard state."""

from collections import Counter
from random import Random
from statistics import median

from .witness import inspect_arm,verdict


FAMILIES = ("memory","scratch","queue")
CONTROLS = ("healthy","spike","shift","missing","unavailable","interruption")


def score(run,records,keys,protected,family):
    arms = [inspect_arm(run,r,k) for r,k in zip(records,keys,strict=True)]
    a,b = arms[1-protected],arms[protected]
    control,trial = records[1-protected],records[protected]
    if control.get("action") or any(p.get("action") for p in control["frames"]):
        raise ValueError("cross-target action")
    action = trial.get("action")
    if action and (action["identity"]!=trial["identity"] or action["run"]!=run.uid):
        raise ValueError("cross-target action")
    outcome = verdict(run,control,trial,[keys[1-protected],keys[protected]],family)
    if family=="queue":
        # Verify actual reserve progress, subsequent rollback and deadline
        # improvement independently of the controller's relief flag.
        frames = trial["frames"]
        worked = action and any(f.get("action")==action["id"] and f["reserve_done"]>0 for f in frames)
        retired = worked and frames[-1]["restored"] and not frames[-1]["reserve"]
        outcome = "fewer_late" if (action and action.get("restored") and not action.get("cancelled")
                  and action["family"]=="queue" and retired and not a["failure"] and not b["failure"]
                  and action["effective"] is not None and action["warning"]+30<=action["requested"]<=action["effective"]
                  and b["completed"]==a["completed"]==len(run.offers) and b["late"]<a["late"]) else "no_benefit"
    if family in CONTROLS:
        outcome = "control"
    for i,r in enumerate(records):
        times = sorted((row["at"]-row["sent"])*1000 for row in r["responses"])
        arms[i].update(p95_ms=round(times[(95*len(times)-1)//100],2),
                       retries=r.get("retries",0),
                       completion_ratio=arms[i]["completed"]/len(run.offers))
    effect = action and action["effective"]
    return dict(result=outcome,control=a,protected=b,action=bool(action),effect=effect,
                latency=effect-action["warning"] if effect is not None else None,
                lead=a["exit_at"]-action["warning"] if action and a["exit_at"] is not None else None,
                cost_s=(action.get("restored_at",trial["observed_until"])-effect if effect is not None else 0),
                failed_action=bool(action and (not action.get("restored") or not action.get("relief")
                                               or action.get("cancelled"))))


def interruption_control(run,records,keys,protected):
    """Intentional external stops are outside the crash table, including for both arms."""
    arms = []
    for r,key in zip(records,keys,strict=True):
        if not r["operator_stop"] or not r["lost_progress"] or r["exit_at"] is None or r.get("action"):
            raise ValueError("unconfirmed interruption")
        # Still verify each signed receipt and every offer, without interpreting
        # this known stop's exit code as evidence of a crash.
        checked = inspect_arm(run,r,key,interrupted=True)
        checked["failure"] = None
        arms.append(checked)
    return dict(result="interruption_only",control=arms[1-protected],protected=arms[protected],
                action=False,failed_action=False,lead=None,cost_s=0,latency=None)


def summary(rows):
    groups = {}
    complete = len(rows)==60 and len({(r["family"],r["seed"]) for r in rows})==60
    for family in FAMILIES+CONTROLS:
        all_rows = [r for r in rows if r["family"]==family]
        expected = set(range(5100,5110) if family in FAMILIES else range(5200,5205))
        valid = [r["score"] for r in all_rows if "score" in r]
        counts = Counter()
        diffs = []
        for row in valid:
            control,protected = row["control"],row["protected"]
            a,b = bool(control["failure"]),bool(protected["failure"])
            if family=="interruption":
                counts["intentional"] += 1
                continue
            counts["both" if a and b else "control_only" if a else "protected_only" if b else "neither"] += 1
            diffs.append(int(a)-int(b))
        leads = [r["lead"] for r in valid if r["lead"] is not None]
        rng = Random(731)
        ci = sorted(sum(rng.choices(diffs,k=len(diffs)))/len(diffs) for _ in range(1000)) if diffs else []
        groups[family] = dict(attempts=len(all_rows),invalid=len(all_rows)-len(valid),intentional=counts["intentional"],
                              pairs={k:counts[k] for k in ("both","control_only","protected_only","neither")},
                              credited=sum(r["result"]=="prevented" for r in valid),
                              actions=sum(r["action"] for r in valid),
                              failed_actions=sum(r["failed_action"] for r in valid),
                              median_lead_s=median(leads) if leads else None,
                              risk_difference=sum(diffs)/len(diffs) if diffs else None,
                              ci95=[ci[24],ci[974]] if ci else None,
                              cost_s=sum(r["cost_s"] for r in valid),
                              **{lane:{k:sum(r[lane][k] for r in valid) for k in
                                 ("offered","accepted","completed","failed","rejected","late","duplicates")}
                                 for lane in ("control","protected")})
        if (len(valid)!=len(expected) or {r["seed"] for r in all_rows}!=expected or counts["protected_only"]
                or family in ("memory","scratch") and groups[family]["credited"]<8
                or family in CONTROLS and groups[family]["actions"]):
            complete = False
    return dict(attempts=len(rows),groups=groups,decision="rehearsal_only" if complete else "hold")
