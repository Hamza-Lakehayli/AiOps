"""Local follow-up of an exact confirming request, never a new decision owner."""

from ops86.guidance import valid_source
from ops931.profiles import ProfileMonitor


def check(case,policy,spans,child,now):
    """One read of the bounded trace map. No inference, I/O or tool dispatch."""
    facts = case["evidence"]
    if (case["resolved"] is not None or case.get("contradicted") or case.get("followup")
            or case["reason"] not in ("timeout","latency_p95")
            or not 0<=now-case["opened"]<=30 or child.get("excluded")
            or child["received"]<case["opened"] or facts.get("namespace")!=policy["namespace"]):
        return None
    parent = spans.get(child["parent"])
    if (not parent or parent.get("excluded") or parent["event"]!=facts.get("trigger")
            or child["service"]==parent["service"]
            or parent["service"]!=case["service"] or parent["trace"]!=child["trace"]
            or child["start"]<parent["start"] or child["at"]>parent["at"]
            or not any(e["source"]==case["service"] and e["target"]==child["service"]
                       and e["relation"]=="calls" for e in policy["edges"])):
        return None
    db = child.get("database")
    limit = child.get("timeout")
    if not db or db["lock_wait_ms"] is None or not limit or not limit["breach"]:
        return None
    citations = [db["document"],*limit["documents"]]
    if not all(valid_source(k,policy["references"].get(k)) for k in citations):
        return None
    return dict(at=now,service=child["service"],version=policy["nodes"][child["service"]]["version"],
                state="supported" if db["mechanism"]=="relation_lock" else "opposed",
                wait_ms=db["lock_wait_ms"],limit_ms=db["limit_ms"],duration_ms=child["duration"],
                timeout_ms=limit["threshold"],events=[parent["event"],child["event"]],
                documents=citations,authority=False)


def compatible(case,prior):
    return (prior["app"]==case["app"] and prior["service"]==case["service"]
            and prior.get("operation_id")==case.get("operation_id") and prior["reason"]==case["reason"]
            and prior["evidence"].get("contract")==case["evidence"].get("contract")
            and prior["resolved"] is not None and prior["resolved"]<case["opened"]
            and prior.get("verification",{}).get("at",float("inf"))<=case["opened"])


class InvestigationMonitor(ProfileMonitor):
    def project(self,app,data):
        with self.lock:
            result = super().project(app,data)
            span = data.get("span")
            if (not span or not span["parent"] or data["exclude"] or data["lock_wait"] is None
                    or result["status"] in ("rejected","unmapped")):
                return result
            child = app.graph.spans.get(span["key"])
            if child is None or child["event"]!=result["trigger"]:
                return result
            now = self.clock()
            for case in self.active.values():
                if case["app"]!=app.key or case["evidence"].get("contract")!=data["contract"]:
                    continue
                evidence = check(case,app.policy,app.graph.spans,child,now)
                if evidence:
                    self.persist(dict(case,followup=evidence))
                    case["followup"] = evidence
            return result

    def memories(self,case):
        if not case["evidence"].get("contract"):
            return []
        return [dict(id=old["id"],resolved=old["resolved"],**old["verification"])
                for old in reversed(self.incidents.values()) if compatible(case,old)][:3]

    def review_case(self,uid,review):
        with self.lock:
            case = self.incidents.get(uid)
            if (not case or case["resolved"] is None or not case.get("followup")
                    or case.get("review_revision",0)!=review.revision):
                raise ValueError("Unavailable or stale")
            updated = dict(case,review_revision=review.revision+1)
            if review.cause=="withdraw":
                if not case.get("verification") or review.action!="none" or review.outcome!="unverified":
                    raise ValueError("Invalid withdrawal")
                updated.pop("verification")
            else:
                if (review.action=="none" and review.outcome!="unverified"
                        or review.cause=="relation_lock" and case["followup"]["state"]!="supported"):
                    raise ValueError("Unsupported attribution")
                updated["verification"] = dict(at=self.clock(),cause=review.cause,action=review.action,
                    outcome=review.outcome,origin="operator",authority=False)
            self.persist(updated)
            case.pop("verification",None)
            case.update(updated)
            return dict(revision=updated["review_revision"],authority=False)
