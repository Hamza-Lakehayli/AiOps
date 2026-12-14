"""Bounded, read-only diagnostic observations at the original confirmation tick."""

from collections import Counter, defaultdict
from contextlib import closing
import json
from math import isfinite
import sqlite3
from statistics import median

from ops7.identity import SHOP
from ops7.windows import gauge, percentile, series
from ops8.investigate import JOURNEY, SCOPE, collect, deployments, investigate
from ops81.memory import digest
from ops81.retrieve import retrieve


def request_paths(spans):
    """Partition elapsed time on each slow, successful request before aggregating."""
    children = defaultdict(list)
    occurrences = Counter()
    for service in ("gateway", "orders", "payments"):
        for event in spans.get(service, ()):
            occurrences[event["trace_id"], event["span_id"]] += 1
            children[event["trace_id"], event["parent_id"], service].append(event)

    def child(parent, service):
        if not parent or parent["dependency"] != service:
            return None
        rows = children[parent["trace_id"], parent["span_id"], service]
        if len(rows) != 1 or occurrences[rows[0]["trace_id"], rows[0]["span_id"]] != 1:
            return None
        return rows[0]

    counts, shares, times = Counter(), defaultdict(list), []
    for root in spans.get("gateway", ()):
        if (root["parent_id"] is not None or root["result"] == "declined"
                or occurrences[root["trace_id"], root["span_id"]] != 1):
            continue
        counts["requests"] += 1
        order = child(root, "orders")
        payment = child(order, "payments")
        if root["result"] != "ok":
            counts["errors"] += 1
            if order and order["result"] in ("error", "timeout"):
                counts["order_errors"] += 1
                if payment and payment["result"] in ("error", "timeout"):
                    counts["payment_errors"] += 1
            continue
        times.append(root["duration_ms"])
        counts["paired_success"] += bool(order and order["result"] == "ok")
        if root["duration_ms"] <= 1000:
            continue
        counts["slow"] += 1
        if not payment or order["result"] != "ok" or payment["result"] != "ok":
            continue
        g, o, p = (s["duration_ms"] for s in (root, order, payment))
        if not 0 <= p <= o <= g:
            continue
        counts["matched_slow"] += 1
        for service, duration in (("gateway", g-o), ("orders", o-p), ("payments", p)):
            shares[service].append(duration/g)
    return dict(counts=dict(counts), p95_ms=percentile(times),
                median_shares={k:round(median(v), 4) for k,v in shares.items()})


def worker(windows):
    values = {}
    for key in ("arrivals", "completions"):
        samples = series(windows, 60, key)
        values[key] = (sum(v for _,v in samples)/(5*len(samples)) if len(samples) >= 11
                       and windows[60]["quality"].get("fulfilment") == "ready" else None)
    return dict(**values, depth=gauge(windows, "queue_depth"), oldest_s=gauge(windows, "oldest_age"))


def supplemental(case, releases, document):
    """Optional measurements from a separate payment diagnostics export, never a live DB client."""
    if document is None:
        return []
    version = releases.get("payments")
    identity = dict(scope=SCOPE, journey=JOURNEY, incident=case["incident"], service="payments", version=version)
    if (not version or not isinstance(document, dict) or set(document) != {*identity, "samples"}
            or any(document[k] != v for k,v in identity.items())):
        raise ValueError("Diagnostic scope or release mismatch")
    rows = document["samples"]
    if not isinstance(rows, list) or len(rows) > 60:
        raise ValueError("Invalid diagnostic sample count")
    tick = case["cutoff"]
    seen, accepted = set(), []
    for row in rows:
        if (not isinstance(row, dict) or not {"at", "available"} <= set(row)
                or set(row)-{"at", "available", "db_used", "db_limit", "db_wait_ms", "cpu_ratio"}
                or any(type(v) not in (float, int) or not isfinite(v) or v < 0 for v in row.values())):
            raise ValueError("Invalid diagnostic reading")
        if not tick-60 <= row["at"] < tick or not row["at"] <= row["available"] <= min(tick, row["at"]+30):
            continue
        if (row["at"] in seen or row.get("cpu_ratio", 0) > 1 or
                ("db_used" in row) != ("db_limit" in row)
                or "db_used" in row and (type(row["db_used"]) is not int or type(row["db_limit"]) is not int
                                          or not row["db_limit"] or row["db_used"] > row["db_limit"])):
            raise ValueError("Duplicate or out-of-range reading")
        seen.add(row["at"])
        accepted.append(row)
    return accepted


def sustained(samples, tick, field):
    """Use a fresh, sustained sequence instead of extrapolating from a single gauge."""
    rows = sorted((r for r in samples if field in r), key=lambda r:r["at"])
    if len(rows) < 3 or rows[-1]["at"] < tick-10 or rows[-1]["at"]-rows[0]["at"] < 10:
        return None
    return rows


def gather(case, windows, baseline, onset, releases, diagnostics=None):
    if (case["scope"], case["journey"]) != (SCOPE, JOURNEY) or onset > case["cutoff"]:
        raise ValueError("Invalid investigation boundary")
    tick = case["cutoff"]
    facts, calls, pending = {}, [], {}

    def add(tool, code, value, end=tick, source="projection"):
        key = digest([SCOPE, JOURNEY, case["incident"], end, tool, code, source, value])[:24]
        facts[code] = dict(id=key, tool=tool, code=code, value=value, source=source, from_s=end-60, until_s=end)
        if tool not in calls:
            calls.append(tool)

    add("visibility", "quality", windows[60]["quality"])
    add("visibility", "baseline_quality", baseline[60]["quality"], onset-120)
    if case["family"] == "fulfilment_delay":
        add("worker_progress", "current_worker", worker(windows))
        add("worker_progress", "baseline_worker", worker(baseline), onset-120)
    else:
        paths = request_paths(windows[60]["spans"])
        add("linked_requests", "paths", paths)
        add("linked_requests", "baseline_paths", request_paths(baseline[60]["spans"]), onset-120)
        if case["family"] == "checkout_latency":
            add("payment_metrics", "http_concurrency", gauge(windows, "pool_usage", "payments"))
            rows = supplemental(case, releases, diagnostics)
            cpu = sustained(rows, tick, "cpu_ratio")
            if cpu:
                add("host_metrics", "cpu_ratio", median(r["cpu_ratio"] for r in cpu), source="supplement")
            else:
                local = [{"at":at, "cpu_ratio":v} for at,v in series(windows, 60, "cpu", "payments")]
                samples = sustained(local, tick, "cpu_ratio")
                add("host_metrics", "cpu_ratio", median(r["cpu_ratio"] for r in samples) if samples else None)
            paired = sustained([r for r in rows if "db_used" in r], tick, "db_wait_ms")
            pool = None
            if paired:
                pool = dict(samples=len(paired), utilization=median(r["db_used"]/r["db_limit"] for r in paired),
                            wait_ms=median(r["db_wait_ms"] for r in paired),
                            blocked=sum(r["db_used"] >= .95*r["db_limit"] and r["db_wait_ms"] >= 500
                                        for r in paired)/len(paired))
            add("database_health", "db_pool", pool, source="supplement" if paired else "unmeasured")
            pending["paired"] = paired or []
    return dict(facts=facts, tools=calls, onset=onset, cutoff=tick, versions=releases, pending=pending)


def collect_case(path, uid, home, mode, method, diagnostics=None):
    case = investigate(path, uid, context_home=home, mode=mode, method=method)
    if mode != "off":
        case["knowledge"] = retrieve(home, case, mode, method)
    tick = case["cutoff"]
    with closing(sqlite3.connect(path.resolve().as_uri()+"?mode=ro", uri=True, timeout=1)) as db:
        db.execute("BEGIN")
        row = db.execute("""SELECT snapshot FROM incident_history WHERE incident=? AND revision=1
                            AND transition='initial'""", (case["incident"],)).fetchone()
        decision = json.loads(json.loads(row[0])["evidence"])["decision"]
        onset = decision["onset"]
        if decision["tick"] != tick or not 0 <= tick-onset <= 900:
            raise ValueError("Changed incident revision")
        windows, _ = collect(db, tick)
        baseline, _ = collect(db, onset-120)
        releases = deployments(db, sorted(SHOP), tick)
    return case, gather(case, windows, baseline, onset, releases, diagnostics)
