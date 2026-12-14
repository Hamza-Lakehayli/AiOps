"""Read-only checkout investigation at the time of the original incident decision."""

import argparse
from collections import Counter
from contextlib import closing
from datetime import datetime
from hashlib import sha256
import json
import sqlite3

from ops7.identity import SHOP
from ops7.incidents import SERVICES
from ops7.profile import load_profile
from ops7.windows import build, gauge, percentile, series
from ops81.catalog import CONTEXT

SCOPE = "pilot/lab"
JOURNEY = "checkout"
OPERATIONS = {"gateway":"checkout", "orders":"submit", "payments":"authorize", "fulfilment":"process"}
MAX_ROWS = 50000


def versions(db, finding, tick):
    """Deployment state can predate the 15-minute symptom window."""
    if finding not in CONTEXT:
        return {}
    return deployments(db, CONTEXT[finding][1], tick)


def deployments(db, services, tick):
    result = {}
    for service in services:
        latest = None
        rows = db.execute("""SELECT o.payload,o.received,p.available FROM outbox o
            JOIN projection p ON p.seq=o.seq WHERE o.scope=? AND o.service=? AND o.received<=?
            AND p.history_only=0 AND p.available<=? AND json_extract(o.payload,'$.kind')='change'
            ORDER BY o.received DESC,o.seq DESC""", (SCOPE, service, tick, tick))
        for raw, received, available in rows:
            if latest and received < latest[0]-5:
                break
            event = json.loads(raw)
            at = datetime.fromisoformat(event["at"]).timestamp()
            if (event["service"] != service or event["operation"] != OPERATIONS[service]
                    or event["data"]["resource"] != "deployment" or at >= tick
                    or not -5 <= received-at <= 30 or not received <= available <= at+30):
                continue
            if latest is None or at > latest[0]:
                latest = at, event["data"]["version"]
            elif at == latest[0] and event["data"]["version"] != latest[1]:
                return {}
        if latest is None:
            return {}
        result[service] = latest[1]
    return result


def collect(db, tick):
    """Only records committed by the decision tick, within the scoped projection."""
    since = db.execute("SELECT MIN(received) FROM outbox WHERE scope=? AND service IN (?,?,?,?)",
                       (SCOPE, *sorted(SHOP))).fetchone()[0]
    rows = db.execute("""SELECT o.service,o.received,p.available,o.payload FROM outbox o
        JOIN projection p ON p.seq=o.seq WHERE o.scope=? AND o.service IN (?,?,?,?)
        AND o.received BETWEEN ? AND ? AND p.available<=? AND p.history_only=0
        ORDER BY p.available,o.seq LIMIT ?""", (SCOPE, *sorted(SHOP), tick-905, tick, tick, MAX_ROWS+1))
    events = []
    seen = set()
    for i, (service, received, available, raw) in enumerate(rows):
        if i >= MAX_ROWS:
            raise ValueError("Investigation window exceeds the event limit")
        event = json.loads(raw)
        at = datetime.fromisoformat(event["at"]).timestamp()
        key = service, event["id"]
        if (event["service"] != service or event["operation"] != OPERATIONS[service] or key in seen
                or not tick-900 <= at < tick or not received <= available <= tick
                or not -5 <= received-at <= 30 or available-at > 30):
            continue
        seen.add(key)
        events.append((received, available, event))
    return build(events, tick, since if since is not None else tick, sorted(SHOP)), events


def traces(spans):
    """Join by both trace and parent, never by proximity or shared customer data."""
    roots = {(d["trace_id"], d["span_id"]) for d in spans.get("gateway", ())
             if d["dependency"] == "orders" and d["parent_id"] is None}
    orders = {(d["trace_id"], d["span_id"]) for d in spans.get("orders", ())
              if d["dependency"] == "payments" and (d["trace_id"], d["parent_id"]) in roots}
    payments = [d["duration_ms"] for d in spans.get("payments", ())
                if d["result"] == "ok" and (d["trace_id"], d["parent_id"]) in orders]
    return dict(linked_orders=len(orders), successful_payment_paths=len(payments),
                payment_p95_ms=percentile(payments))


def assemble(uid, decision, windows, events):
    tick, family = decision["tick"], decision["family"]
    facts, changes, logs = [], [], Counter()
    def add(service, code, value, width=60):
        identity = json.dumps([SCOPE, JOURNEY, uid, tick, service, code, width, value],
                              sort_keys=True, allow_nan=False)
        ref = sha256(identity.encode()).hexdigest()[:20]
        facts.append(dict(id=ref, service=service, code=code, value=value, from_s=tick-width, until_s=tick))
        return ref

    symptom = add(SERVICES[family], family, dict(value=decision["value"], count=decision["count"]),
                  300 if family == "fulfilment_delay" else 60)
    for _, _, event in events:
        service, kind, data = event["service"], event["kind"], event["data"]
        at = datetime.fromisoformat(event["at"]).timestamp()
        if kind == "change":
            changes.append(dict(at=at, service=service, version=data["version"], resource=data["resource"]))
        elif kind == "log" and at >= tick-60 and data["code"] in ("failed", "retry", "gap", "unavailable"):
            logs[f'{service}:{data["code"]}'] += 1
    recent = windows[60]
    quality = {str(width):windows[width]["quality"] for width in (60, 300)}
    add("checkout", "log_counts", dict(logs))
    joined = traces(recent["spans"])
    links = add("checkout", "linked_spans", joined)
    add("checkout", "recent_changes", sorted(changes, key=lambda r:r["at"], reverse=True)[:5], 900)
    candidates = []
    def hypothesis(code, supporting, against, missing):
        candidates.append(dict(code=code, support=supporting, contradictions=against, missing=missing,
                               status="insufficient" if missing else "opposed" if against else "supported"))

    if family == "fulfilment_delay":
        missing, support, opposed = [], [symptom], []
        for width in (60, 300):
            arrivals, completions = (series(windows, width, key) for key in ("arrivals", "completions"))
            if (windows[width]["quality"]["fulfilment"] != "ready"
                    or min(len(arrivals), len(completions)) < .9*width/5):
                missing.append(f"worker_{width}s")
                continue
            net = sum(v for _,v in arrivals)-sum(v for _,v in completions)
            ref = add("fulfilment", "net_jobs", net, width)
            (support if net > 0 else opposed).append(ref)
        depth = gauge(windows, "queue_depth")
        if depth is None:
            missing.append("queue_depth")
        else:
            ref = add("fulfilment", "queue_depth", depth)
            (support if depth > 0 else opposed).append(ref)
        hypothesis("queue_pressure", support, opposed, missing)
    elif family == "checkout_latency":
        missing = [s for s in ("gateway", "orders", "payments") if recent["quality"][s] != "ready"]
        if joined["successful_payment_paths"] < 10:
            missing.append("dependency_links")
        duration = joined["payment_p95_ms"]
        support, opposed = [symptom, links], []
        if duration is None:
            missing.append("payment_spans")
        else:
            ref = add("payments", "p95_ms", round(duration, 3))
            (support if duration > 500 else opposed).append(ref)
        hypothesis("payment_latency", support, opposed, missing)
    else:
        missing = [s for s in ("gateway", "orders") if recent["quality"][s] != "ready"]
        if not joined["linked_orders"]:
            missing.append("dependency_links")
        support, opposed = [symptom], []
        for svc in ("gateway", "orders"):
            spans = recent["spans"].get(svc, [])
            if not spans:
                missing.append(f"{svc}_spans")
                continue
            errors = sum(d["result"] in ("error", "timeout") for d in spans)
            ref = add(svc, "failed_spans", dict(errors=errors, total=len(spans)))
            (support if (errors > 0) == (svc == "gateway") else opposed).append(ref)
        hypothesis("gateway_only_errors", support, opposed, missing)
    supported = [c["code"] for c in candidates if c["status"] == "supported"]
    return dict(schema=1, scope=SCOPE, journey=JOURNEY, incident=uid, family=family,
                cutoff=tick, quality=quality, evidence=facts, hypotheses=candidates,
                finding=supported[0] if len(supported) == 1 else "unknown", authority=False)


def investigate(path, uid=None, *, context_home=None, mode="initial", method="lexical"):
    if not path.is_file():
        raise ValueError("No platform database for this profile")
    with closing(sqlite3.connect(path.resolve().as_uri()+"?mode=ro", uri=True, timeout=1)) as db:
        db.execute("BEGIN")
        row = db.execute("""SELECT h.incident,h.at,h.snapshot FROM incident_history h
            JOIN incidents i ON i.id=h.incident WHERE i.scope=? AND i.journey=?
            AND h.revision=1 AND h.transition='initial' AND (? IS NULL OR h.incident=?)
            ORDER BY h.at DESC,h.seq DESC LIMIT 1""", (SCOPE, JOURNEY, uid, uid)).fetchone()
        if not row:
            raise ValueError("No matching initial incident for this profile")
        key, published, raw = row
        case = json.loads(raw)
        decision = json.loads(case["evidence"])["decision"]
        if (case["scope"] != SCOPE or case["journey"] != JOURNEY or case["id"] != key
                or case["family"] != decision["family"] or case["service"] != SERVICES.get(case["family"])
                or decision["state"] != "confirmed" or not 0 <= decision["tick"] <= published):
            raise ValueError("Invalid incident snapshot")
        windows, events = collect(db, decision["tick"])
        result = assemble(key, decision, windows, events)
        result["versions"] = versions(db, result["finding"], decision["tick"])
        if context_home is not None and mode != "off":
            releases = deployments(db, sorted(SHOP), decision["tick"])
    if context_home is not None and mode != "off":
        from ops812.context import enrich
        result["application_context"] = enrich(context_home, result, releases, windows, mode, method)
    return result


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--incident", help="Local incident ID (default: latest checkout incident)")
    parser.add_argument("--advisor", choices=("off", "nvidia", "local", "auto"), default="nvidia",
                        help="NVIDIA by default; local: Ollama; auto: Ollama then NVIDIA on timeout")
    parser.add_argument("--knowledge", choices=("initial", "current", "off"), default="initial")
    parser.add_argument("--retrieval", choices=("lexical", "hybrid"), default="lexical")
    args = parser.parse_args()
    home = load_profile().home
    try:
        case = investigate(home/"platform.sqlite", args.incident, context_home=home,
                           mode=args.knowledge, method=args.retrieval)
    except (sqlite3.Error, ValueError, KeyError, TypeError):
        parser.exit(1, "Investigation unavailable. Check the local profile and incident ID.\n")
    if args.knowledge != "off":
        from ops81.retrieve import retrieve
        case["knowledge"] = retrieve(home, case, args.knowledge, args.retrieval)
    if args.advisor != "off":
        from .advisor import advise
        case["advisor"] = advise(case, args.advisor)
    print(json.dumps(case, indent=2, allow_nan=False))
