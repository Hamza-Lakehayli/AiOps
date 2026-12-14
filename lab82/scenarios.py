"""Synthetic service effects. Only the evaluator sees the injected treatment."""

from random import Random

from ops7.identity import SHOP
from ops7.windows import percentile
from ops8.investigate import assemble
from ops81 import memory, retrieve
from ops81.catalog import CONTEXT
from ops811 import library
from ops812.context import enrich
from ops82.probes import gather
from lab812.evaluate import SHOP as MANIFEST

FIRST = 6_200_000
REPEATS = 20
TARGETS = {
    "pool": "payment_pool", "cpu": "payment_cpu", "authorization": "payment_latency",
    "orders": "order_latency", "gateway": "gateway_latency", "entry_errors": "gateway_failure",
    "order_errors": "order_failure", "surge": "demand_surge", "slow_worker": "worker_slowdown",
    "ambiguous": None, "broken_trace": None, "transient": None,
}


def prepare(home):
    library.review(home, library.stage(home, MANIFEST), "approve")
    for ref in memory.put(home, memory.guide_documents()):
        memory.review(home, ref, "approve")


def traffic(rng, fault, n):
    """Construct nested durations from independently sampled service contributions."""
    spans = {s:[] for s in ("gateway", "orders", "payments")}
    for i in range(n):
        g, o, p = rng.uniform(12, 55), rng.uniform(25, 80), rng.uniform(60, 175)
        if fault in ("pool", "cpu", "ambiguous", "authorization", "broken_trace"):
            p += rng.uniform(950, 1900)
        elif fault == "orders":
            o += rng.uniform(1000, 1650)
        elif fault == "gateway":
            g += rng.uniform(1000, 1650)
        failed = fault in ("entry_errors", "order_errors") and i % 7 == 0
        result = "error" if failed else "ok"
        def add(service, parent, target, duration):
            spans[service].append(dict(trace_id=str(i), span_id=service, parent_id=parent, dependency=target,
                                       duration_ms=duration, result=result))
        add("gateway", None, "orders", g+o+p)
        if failed and fault == "entry_errors":
            continue
        add("orders", "gateway", "payments", o+p)
        if failed or rng.random() < .06:
            continue
        add("payments", "orphan" if fault == "broken_trace" else "orders", "payments", p)
    return spans


def window(rng, fault, tick):
    calls = traffic(rng, fault, rng.randint(60, 95))
    metrics = {}
    incoming = rng.uniform(2.5, 3.4) if fault == "surge" else rng.uniform(1.08, 1.28)
    rate = rng.uniform(.38, .72) if fault == "slow_worker" else 1.85 if fault == "surge" else incoming
    for name, speed in (("arrivals", incoming), ("completions", rate)):
        metrics["fulfilment", name] = [(tick-5*i, round(5*speed+rng.uniform(-.8, .8))) for i in range(60, 0, -1)]
    metrics["payments", "pool_usage"] = [(tick-1, rng.choice((.25, .8, 1.)))]
    delayed = fault in ("surge", "slow_worker", "transient")
    metrics["fulfilment", "queue_depth"] = [(tick-1, rng.randint(180, 385) if delayed else 1)]
    metrics["fulfilment", "oldest_age"] = [(tick-1, rng.uniform(140, 180) if delayed and fault != "transient" else 9)]
    return {w:dict(quality=dict.fromkeys(sorted(SHOP), "ready"), spans=calls, metrics={
        k:[v for v in samples if v[0] >= tick-w] for k,samples in metrics.items()}) for w in (60, 300)}


def measurements(rng, fault, tick):
    samples = []
    for delta in range(30, 0, -5):
        row = dict(at=tick-delta, available=tick-delta+1)
        if fault != "authorization":
            busy = fault in ("pool", "ambiguous")
            row.update(db_limit=50, db_used=rng.randint(48, 50) if busy else rng.randint(15, 50),
                       db_wait_ms=rng.uniform(600, 1150) if busy else rng.randint(1, 60),
                       cpu_ratio=rng.uniform(.91, .99) if fault in ("cpu", "ambiguous") else rng.uniform(.1, .86))
        samples.append(row)
    return dict(scope="pilot/lab", journey="checkout", incident="fixture", service="payments", version="v1",
                samples=samples)


def sample(fault, seed, home=None):
    if fault not in TARGETS:
        raise ValueError("Unknown treatment")
    rng = Random(seed)
    tick = 3600
    current = window(rng, fault, tick)
    spans = current[60]["spans"]["gateway"]
    if fault in ("slow_worker", "surge", "transient"):
        family = "fulfilment_delay"
        value, count = rng.uniform(.08, .34), rng.randint(270, 480)
    elif fault in ("entry_errors", "order_errors"):
        family = "checkout_errors"
        count = len(spans)
        value = sum(s["result"] != "ok" for s in spans)/count
    else:
        family = "checkout_latency"
        count = len(spans)
        value = percentile([s["duration_ms"] for s in spans])
    onset = tick-(60 if family == "fulfilment_delay" else 30)
    before = window(rng, None, onset-120)
    decision = dict(family=family, tick=tick, value=value, count=count)
    events = []
    if rng.random() < .7:
        events.append((tick-120, tick-119, dict(at="1970-01-01T00:58:00Z", service="payments",
                      kind="change", data=dict(resource="deployment", version="v1"))))
    case = assemble("fixture", decision, current, events)
    releases = dict.fromkeys(sorted(SHOP), "v1")
    case["versions"] = {s:"v1" for s in CONTEXT.get(case["finding"], (None, ()))[1]}
    if home is not None:
        case["application_context"] = enrich(home, case, releases, current, "current")
        case["knowledge"] = retrieve.retrieve(home, case, "current")
    return case, gather(case, current, before, onset, releases, measurements(rng, fault, tick))
