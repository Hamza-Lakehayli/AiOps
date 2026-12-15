"""Explicit historical reconstruction, no path to a live monitor or its journal."""

from pathlib import Path
from tempfile import TemporaryDirectory

from ops84.extract import fingerprint
from ops86.monitor import Application,Monitor


def replay(policy,archive,until=None):
    batch = archive.read(policy,until)
    contract = fingerprint(policy)
    seen = set()
    previous = None
    facts = []
    with TemporaryDirectory() as tmp:
        clock = 0.
        monitor = Monitor(Path(tmp),18929,lambda:clock,advisor="off")
        probe = policy["namespace"].startswith("local/live/http/")
        app = Application(monitor.home,dict(key="history",name="Rejeu isolé",url=probe,policy=policy))
        monitor.apps = {"history":app}
        app.learner.clock = app.learner.journal.clock = monitor.clock
        for row in batch["records"]:
            data = row["data"]
            service = data["service"]
            if (data["contract"]!=contract or data["namespace"]!=policy["namespace"]
                    or policy["nodes"].get(service,{}).get("version")!=data["version"]
                    or not 0<=data["at"]<=data["received_at"]<=row["available"]
                    or data["digest"]!=fingerprint({k:v for k,v in data.items() if k not in ("digest","received_at")})
                    or data["source_id"] in seen or previous is not None and row["seq"]<=previous):
                raise ValueError("Changed or out-of-scope replay")
            previous = row["seq"]
            seen.add(data["source_id"])
        # Event-time analysis is explicitly retrospective; available is kept
        # for the caller's cutoff. No data is projected with today's timestamp.
        for row in sorted(batch["records"],key=lambda r:(r["data"]["at"],r["seq"])):
            data = row["data"]
            clock = data["at"]
            result = monitor.project(app,data)
            facts.append(dict(seq=row["seq"],at=clock,received=data["received_at"],
                              available=row["available"],status=result["status"],operation_id=data.get("operation_id")))
        cases = [dict(service=c["service"],reason=c["reason"],opened=c["opened"],resolved=c["resolved"],
                      operation=c.get("operation"),operation_id=c.get("operation_id"))
                 for c in monitor.incidents.values()]
    return dict(historical=True,authority=False,observations=facts,incidents=cases,gaps=batch["gaps"])
