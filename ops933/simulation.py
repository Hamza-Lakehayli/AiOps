"""Run only generated input against a disposable, offline decision owner."""

from pathlib import Path
from tempfile import TemporaryDirectory

from ops86.monitor import Application,Monitor
from ops932.operations import alias
from .coverage import inventory


def scenarios(limit):
    ok = (200,limit/2 if limit else 10)
    failure = (503,ok[1])
    # None advances the virtual clock without delivering an event.
    yield "normal",[ok]*4,"----"
    yield "transient",[ok,failure,ok,ok],"----"
    yield "outage",[failure,failure,ok,ok,ok],"-OOOR"
    yield "unassigned",[failure,failure,"unknown","unknown","unknown",ok,ok,ok],"-OOOOOOR"
    yield "missing",[None,None],"--"
    yield "gap",[failure,failure,ok,ok,None,ok,ok,ok],"-OOOOOOR"
    if limit:
        yield "timeout",[(200,limit)]*2+[ok]*3,"-OOOR"


def trial(home,policy,service,name,observations):
    now = 1200
    monitor = Monitor(home,18933,lambda:now,advisor="off")
    app = Application(home,dict(key="fixture",name="Simulation",url=None,policy=policy))
    monitor.apps = {app.key:app}
    app.learner.clock = app.learner.journal.clock = monitor.clock
    method,route = name.split(" ",1)
    states = []
    for i,point in enumerate(observations):
        now += 61 if point is None else 1
        if point is not None:
            status,duration = (200,0) if point=="unknown" else point
            result = monitor.ingest(app,dict(id=str(i),at=now,namespace=policy["namespace"],
                service=service,version=policy["nodes"][service]["version"],method=method,
                route=None if point=="unknown" else route,status=status,duration_ms=duration))
            if result["status"]=="rejected":
                return "rejected"
        current = [c for c in monitor.incidents.values() if c.get("operation")==name and c["service"]==service]
        states.append("-" if not current else "!" if len(current)!=1 else
                      "R" if current[0]["resolved"] is not None else "O")
    return "".join(states)


def simulate(policy,contract,uid):
    target = next(((service,name) for service,name in inventory(policy)
                   if alias(contract,service,name)==uid),None)
    if not target or not policy["nodes"][target[0]]["version"]:
        raise ValueError("unknown_operation")
    service,name = target
    limit = next((r["threshold"] for r in policy["checks"]
                  if r["service"]==service and r["metric"]=="timeout"),None)
    rows = []
    with TemporaryDirectory() as tmp:
        for label,inputs,expected in scenarios(limit):
            actual = trial(Path(tmp)/label,policy,service,name,inputs)
            rows.append(dict(scenario=label,expected=expected,actual=actual,passed=expected==actual,
                             samples=sum(p is not None for p in inputs)))
    return dict(synthetic=True,authority=False,operation=name,service=service,results=rows)
