"""Independent in-memory sales report renderer using the public HTTP contract."""

import csv
from datetime import datetime, timezone
import io
import time
from uuid import uuid4


def render(counter):
    start = time.monotonic()
    output = io.StringIO()
    writer = csv.writer(output)
    writer.writerow(["item", "quantity"])
    writer.writerows((i, (counter+i)%7) for i in range(25))
    elapsed = (time.monotonic()-start)*1000
    now = datetime.now(timezone.utc).isoformat().replace("+00:00","Z")
    trace = uuid4().hex
    signals = [
        ("log",dict(level="info",code="succeeded")),
        ("span",dict(trace_id=trace,span_id=uuid4().hex,parent_id=None,dependency="reports",
                     duration_ms=elapsed,result="ok")),
        ("business",dict(transaction_ref=trace,stage="rendered",result="ok",elapsed_ms=elapsed)),
    ]
    if counter == 0:
        signals.append(("change",dict(version="v1",resource="deployment")))
    if counter % 5 == 0:
        signals.append(("metric",dict(name="heartbeat",unit="count",value=1,interval_s=5)))
    return [dict(id=str(uuid4()), service="reports", instance="renderer-a", operation="render", at=now,
                 kind=kind,data=data) for kind,data in signals]


def send(client, credential, events):
    return client.post("/v1/telemetry", headers={"Authorization":"Bearer "+credential},
                       json={"schema":1,"events":events})
