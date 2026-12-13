"""Freeze independent prevention and mitigation recipes before measuring outcomes."""

import argparse
from ops7.policy import qualification,VERSION,LIMIT,SPACING,LIFETIME,DELAY
from . import evidence,soak
from .arms import ARMS
from .workloads import manifest,study_path

SIZES = {"main":64,"shift":64}


def control_code():
    return evidence.code("ops7.policy","ops7.leases","ops7.proposals","ops7.verify_action",
                         "ops7.audit","shop.standby","ops7.control")


def inputs(root):
    gate = qualification(root)
    if not gate.digest:
        raise ValueError("Missing or invalid service evidence")
    return dict(soak=evidence.verify(root/"soak",soak.inputs(root)),eligible=gate.eligible,
                policy=gate.digest,version=VERSION,arms=ARMS,control_code=control_code(),
                code=evidence.code("lab7.arms","lab7.trials","lab7.effects","lab7.recovery","lab7.release"),
                lease=LIFETIME,delay=DELAY,spacing=SPACING,limit=LIMIT,
                duty=.1,delay_ratio=1.05,minimum=50,bootstrap=1000,seed=42,
                first=800000,recovery_first=900000,primary="any_fulfilment_delay",unit="workload")


def freeze(root):
    def build(_):
        cohorts = {"prevention":manifest(SIZES,800000),"recovery":manifest(SIZES,900000)}
        existing = evidence.read(root/"protocol/report.json")["records"]
        records = existing+cohorts["prevention"]+cohorts["recovery"]
        if (len({r["digest"] for r in records})!=len(records) or len({r["seed"] for r in records})!=len(records)
                or any(len(rows)!=1280 for rows in cohorts.values())):
            raise ValueError("Duplicated or incomplete paired cohort")
        return cohorts
    return evidence.publish(root/"trial-protocol",inputs(root),build)


if __name__=="__main__":
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("command",choices=["freeze"])
    parser.add_argument("--study",required=True)
    root=study_path(parser.parse_args().study)
    print({k:len(v) for k,v in freeze(root).items()},evidence.verify(root/"trial-protocol"))
