"""Shared finite forecast inputs: no service IDs, scenario fields or future labels."""

from math import isfinite
from statistics import median

from .windows import WIDTHS, gauge, series

FIELDS = ("arrivals", "completions", "retries", "net", "failures", "p95", "utilization")
NAMES = ("depth", "age", *(f"{name}_{width}" for width in WIDTHS for name in FIELDS))


def compose(depth, age, history, totals):
    if depth is None or age is None or not history:
        return None
    values = {"depth":depth, "age":age}
    for width in WIDTHS:
        arrivals, completed, retries, failures, latency, slots = totals[width]
        if arrivals is None or completed is None:
            return None
        utilization = min(1, completed/(2*slots*width)) if slots else None
        block = (arrivals, completed, retries, arrivals-completed, failures, latency, utilization)
        values.update({f"{name}_{width}":v for name,v in zip(FIELDS,block,strict=True)})
    if any(x is not None and not isfinite(x) for x in values.values()):
        return None
    center = median(history)
    scale = max(1, median(abs(x-center) for x in history))
    values["mad"] = (age-center)/scale
    return values


def features(windows):
    if any(windows[900]["quality"].get(s)!="ready" for s in ("fulfilment","gateway")):
        return None
    totals = {}
    for width in WIDTHS:
        def total(name):
            rows = series(windows,width,name)
            return sum(v for _,v in rows) if len(rows)>=.9*width/5 else None
        spans = [s for s in windows[width]["spans"].get("gateway",[]) if s["result"]!="declined"]
        failures = sum(s["result"]!="ok" for s in spans)/len(spans) if spans else None
        totals[width] = (total("arrivals"),total("completions"),total("retries"),failures,
                         windows[width]["latency"].get("gateway"),gauge(windows,"slots"))
    ages = [v for _,v in series(windows,900,"oldest_age")]
    return compose(gauge(windows,"queue_depth"),gauge(windows,"oldest_age"),ages[:-1],totals)
