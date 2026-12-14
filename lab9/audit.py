"""Independent holdout accounting, including launches without a passive episode."""

from collections import defaultdict

from lab7 import evidence
from .study import ARMS, inputs, make_tape, records


def audit(root):
    protocol = evidence.verify(root/"protocol",inputs())
    development = evidence.verify(root/"development",dict(protocol=protocol))
    evaluation = evidence.verify(root/"evaluation",dict(development=development))
    release = evidence.verify(root/"release",dict(evaluation=evaluation))
    pairs = evidence.read(root/"evaluation/pairs.json")
    model = evidence.read(root/"development/report.json")
    strata = defaultdict(list)
    for raw,normal,impaired in zip(records(False),pairs[::2],pairs[1::2],strict=True):
        tape = make_tape(raw)
        if normal["arms"]["passive"]!=impaired["arms"]["passive"]:
            raise ValueError("Measurement loss changed passive truth")
        for row in (normal,impaired):
            if (tape.digest!=row["tape"] or row["seed"]!=raw["seed"] or row["variant"]!=raw["variant"]
                    or row["profile"]!=raw["profile"]):
                raise ValueError("Offer mismatch")
            group = model.get(row["band"],{})
            choice = group["choice"] if group.get("pairs",0)>=8 else "passive"
            arms = row["arms"]
            if choice!=row["choice"] or arms[choice]!=arms["challenger"]:
                raise ValueError("Challenger mismatch")
            for arm in ARMS:
                run = arms[arm]
                if (run["completed"]!=len(tape.offers) or not 0<=run["cost"]<=600
                        or run["setup"]!=(30 if run["start"] is not None else 0)):
                    raise ValueError("Invalid receipt or cost ledger")
            strata[row["regime"]].append(arms)
    groups = {}
    for name,rows in strata.items():
        groups[name] = dict(
            starts_without_passive_episode=sum(r["challenger"]["start"] is not None
                                               and not r["passive"]["episodes"] for r in rows),
            worse_late_vs_passive=sum(r["challenger"]["late"]>r["passive"]["late"] for r in rows),
            worse_late_vs_feedback=sum(r["challenger"]["late"]>r["feedback"]["late"] for r in rows),
            unrecovered=sum(bool(r["challenger"]["episodes"]) and r["challenger"]["recovered"] is None for r in rows),
            controls=sum(not r["passive"]["episodes"] for r in rows),
            control_cost_s=sum(r["challenger"]["cost"] for r in rows if not r["passive"]["episodes"]))
    return dict(release=release,regimes=groups,verified_pairs=len(pairs),authority=False)


if __name__=="__main__":
    print(audit(evidence.ROOT/"artifacts/v9/reserve01"))
