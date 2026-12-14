"""Negative transfer controls on sealed, independently developed applications."""

from lab7 import evidence
from lab86 import score, study as voting
from lab87 import study as catalog
from ops87.otel import normalize
from ops9.shadow import pressure


def reference(root, inputs):
    protocol = evidence.verify(root/"protocol",inputs)
    seal = evidence.verify(root/"collection",dict(protocol=protocol))
    release = evidence.verify(root/"release",dict(collection=seal))
    return release,evidence.read(root/"protocol/report.json")["policy"]


def check(policy,event):
    # Deliberately omit unobserved reserve capacity. A known request delay or
    # queue length must not be enough to size or authorize a reserve.
    try:
        pressure(policy,event,dict(seconds=5,arrivals=0,completed=0,reserve_per_s=None),event["at"])
    except ValueError:
        return 1
    raise ValueError("Unexpected reserve eligibility")


def verify():
    root = voting.study("transfer01")
    first,policy = reference(root,voting.inputs())
    log = evidence.read(root/"collection/observations.json")
    accepted = score.validate(log)
    events = [event for row in log[1:-1] for event in score.events(policy,row["samples"])]
    votes = dict(source=first,accepted=accepted,observations=len(events),
                 abstained=sum(check(policy,e) for e in events),workers=sum(e["service"]=="worker" for e in events))
    root = catalog.ROOT/"artifacts/v87/generalize02"
    second,policy = reference(root,catalog.inputs())
    events = []
    for group in evidence.read(root/"collection/report.json")["episodes"]:
        for row in group:
            (event,_,_), = normalize(policy,"traces",catalog.payload(row,True),row["end"]/1e9)
            events.append(event)
    return dict(voting=votes,postgrest=dict(source=second,observations=len(events),
                abstained=sum(check(policy,e) for e in events)),authority=False,actions=0,
                code=evidence.code("lab9.transfer","ops9.shadow","ops9.policy"))


if __name__=="__main__":
    print(verify())
