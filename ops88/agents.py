"""Case-local evidence specialists. Only the coordinator combines their findings."""

from collections import Counter, defaultdict


CAUSES = {
    "relation_lock":"Contention SQL", "pool_pressure":"Pression sur le pool",
    "cpu_pressure":"Pression CPU", "backlog":"Engorgement de la file",
    "timeout":"Délai dépassé", "latency_p95":"Latence P95", "error_rate":"Erreurs HTTP",
    "ram":"Pression mémoire", "disk":"Occupation du disque", "http":"Échec HTTP",
    "signature":"Code documenté",
}
METRICS = {
    "timeout":("Durée","ms"), "latency_p95":("Latence P95","ms"), "error_rate":("Taux d’erreur","%"),
    "cpu":("CPU","%"), "db_wait":("Acquisition","ms"), "db_limit":("Connexions occupées",""),
    "queue_depth":("File","tâches"), "oldest_age":("Âge de tête","s"), "relation_lock":("Attente de verrou","ms"),
}
MECHANISMS = {"relation_lock","pool_pressure","cpu_pressure","backlog"}
FOCUS = {"relation_lock":"lock", "pool_pressure":"pool", "cpu_pressure":"host", "backlog":"capacity",
         "timeout":"latency", "latency_p95":"latency", "error_rate":"errors", "http":"errors",
         "signature":"documentation", "ram":"host","disk":"host"}
SPECIALISTS = ("measurements","logs","infrastructure","documents","dependencies")


def observation(metric, value, limit, comparator=">="):
    name,unit = METRICS[metric]
    scale = 100 if unit=="%" else 1
    suffix = " "+unit if unit else ""
    return f"{name} : {value*scale:g}{suffix} · alerte si {comparator} {limit*scale:g}{suffix}"


class Register:
    def __init__(self, case):
        self.case = case
        self.service = case["service"]
        self.facts = case["evidence"]
        self.entries = {}
        self.agents = {k:[] for k in SPECIALISTS}
        self.paths = {self.service:[]}
        self.candidates = []
        self.metrics = {}

    def add(self, agent, service, signal, text, source, documents=()):
        ref = f"E{len(self.entries)+1}"
        self.entries[ref] = dict(agent=agent,service=service,signal=signal,text=text,source=source,
                                 documents=list(documents))
        self.agents[agent].append(ref)
        return ref

    def candidate(self, service, cause, support=(), against=(), missing=(), linked=True):
        path = self.paths.get(service) if linked else None
        if path is None:
            state = "unlinked"
        elif against:
            state = "opposed"
        elif missing or not support:
            state = "incomplete"
        else:
            state = "supported" if cause in MECHANISMS else "symptom"
        self.candidates.append(dict(service=service,cause=cause,title=CAUSES[cause],state=state,
                                    support=list(support),against=list(against),missing=list(missing),path=path or []))


def lock_evidence(r, db, source):
    if not db:
        return
    service, value = db["service"], db["lock_wait_ms"]
    if value is None:
        r.candidate(service,"relation_lock",missing=["aiops.db.lock_wait_ms"])
        return
    text = observation("relation_lock",value,db["limit_ms"])
    if db["duration_ms"] is not None:
        text += f" · requête de {db['duration_ms']:g} ms"
    ref = r.add("measurements",service,"relation_lock",text,source,[db["document"]])
    if db["mechanism"] == "relation_lock":
        r.candidate(service,"relation_lock",[ref])
    elif db["state"] == "below_limit":
        r.candidate(service,"relation_lock",against=[ref])
    else:
        r.candidate(service,"relation_lock",[ref],missing=["requête lente concomitante"])


def dependencies(r, app, root):
    """Follow only the confirming span's descendants; never use the five-minute map as proof."""
    if not app or not root:
        return
    children = defaultdict(list)
    for span in app.graph.spans.values():
        if span["trace"] == root["trace"] and span["parent"] and "start" in span:
            children[span["parent"]].append(span)
    queue = [(root,[])]
    seen = {root["key"]}
    while queue and len(seen)<32:
        parent, path = queue.pop(0)
        for child in children[parent["key"]]:
            if len(seen)>=32:
                break
            if (child["key"] in seen or child["start"] < parent["start"]-1e-6
                    or child["at"] > parent["at"]+1e-6):
                continue
            seen.add(child["key"])
            name = child["service"]
            if name == parent["service"]:
                queue.append((child,path))
                continue
            text = (f"{parent['service']} → {name} · {child['duration']:g} ms "
                    f"sur {parent['duration']:g} ms · identifiants et intervalle concordants")
            ref = r.add("dependencies",name,"span",text,[parent["event"],child["event"]])
            chain = [*path,ref]
            r.paths.setdefault(name,chain)
            queue.append((child,chain))
            # Derive downstream duration from the actual child, never a second
            # observation selected by service, trace, or equal timestamp.
            if name != r.service and child.get("timeout"):
                metric = child["timeout"]
                for doc in metric["documents"]:
                    r.facts["citations"][doc] = app.policy["references"][doc]
                duration = r.add("measurements",name,"timeout",
                                 observation("timeout",child["duration"],metric["threshold"],metric["comparator"]),
                                 child["event"],metric["documents"])
                r.candidate(name,"timeout",support=[duration] if metric["breach"] else [],
                            against=[] if metric["breach"] else [duration])
                r.candidates[-1]["path"] = chain
            db = child.get("database")
            if db and name != r.service:
                doc = db["document"]
                r.facts["citations"][doc] = app.policy["references"][doc]
                lock_evidence(r,db,child["event"])
                r.candidates[-1]["path"] = chain


def measurements(r):
    facts = r.facts
    for key,metric in facts.get("evidence",{}).items():
        kind = metric["metric"]
        if metric["service"] != r.service and kind=="timeout" and metric["service"] in r.paths:
            continue
        agent = "infrastructure" if kind=="cpu" else "measurements"
        text = observation(kind,metric["observed"],metric["threshold"],metric["comparator"])
        r.metrics[key] = r.add(agent,metric["service"],kind,text,key,metric["documents"])
    for h in facts.get("hypotheses",[]):
        linked = h["service"]==r.service
        if not linked and h["cause"]=="timeout" and h["service"] in r.paths:
            continue
        r.candidate(h["service"],h["cause"],[r.metrics[k] for k in h["support"]],
                    [r.metrics[k] for k in h["against"]],h["missing"],linked=linked)
    lock_evidence(r,facts.get("database"),facts.get("trigger"))
    status = facts.get("latest_fields",{}).get("status")
    if status and status>=400 and (r.case["reason"].startswith("HTTP ") or
                                   r.case["reason"] in ("Connexion impossible","Délai de connexion dépassé")):
        ref = r.add("measurements",r.service,"http",r.case["reason"],facts["trigger"])
        r.candidate(r.service,"http",[ref])


def infrastructure(r, host):
    if r.case["app"] != "host":
        return  # Host-wide samples cannot establish service-level resource usage.
    facts = r.facts
    ref = r.add("infrastructure",r.service,r.service,
                f"{r.service.upper()} : {facts['observed']:g} % · seuil {facts['threshold']:g} %",facts["at"])
    r.candidate(r.service,"cpu_pressure" if r.service=="cpu" else r.service,[ref])
    if host:
        samples = [s for s in host.samples if facts["at"]-60 <= s["at"] <= facts["at"] and s.get(r.service) is not None]
        if len(samples)>1:
            values = [s[r.service] for s in samples]
            r.add("infrastructure",r.service,"range",
                  f"{len(values)} relevés · de {min(values):g} % à {max(values):g} %",
                  [samples[0]["at"],samples[-1]["at"]])


def logs(r, app):
    for s in r.facts.get("signatures",[]):
        ref = r.add("logs",s["service"],"signature",s["code"],s["event"],[s["document"]])
        r.candidate(s["service"],"signature",[ref],linked=s["service"]==r.service)
    if app:
        recent = [e for e in app.learner.base.events.values() if e["service"]==r.service
                  and r.case["opened"]-60 <= e["at"] <= r.case["opened"]]
        codes = Counter(e["code"] for e in recent if e["code"])
        for code,count in codes.most_common(4):
            ids = [e["ref"] for e in recent if e["code"]==code]
            r.add("logs",r.service,"frequency",f"{code} · {count} occurrence(s) sur 60 s",ids[-3:])
        unmatched = [e["ref"] for e in recent if e["unmatched"]]
        if unmatched:
            r.add("logs",r.service,"unmatched",f"{len(unmatched)} journal(aux) sans signature reconnue sur 60 s",unmatched[-3:])


def documents(r):
    owners = {key:e["service"] for e in r.entries.values() for key in e["documents"]}
    procedures = {item["ref"]:item["node"] for item in r.facts.get("next_checks",[])}
    owners.update(procedures)
    for key,doc in sorted(r.facts.get("citations",{}).items()):
        signal = "procedure" if key in procedures else "document"
        r.add("documents",owners.get(key,r.service),signal,f"{doc['file']} · {doc['locator']}",key,[key])


def coordinate(case, app=None, span=None, host=None):
    r = Register(case)
    dependencies(r,app,span)
    measurements(r)
    infrastructure(r,host)
    logs(r,app)
    documents(r)
    order = ("supported","symptom","opposed","incomplete","unlinked")
    ranked = sorted(r.candidates,key=lambda h:(order.index(h["state"]),-len(h["support"])))
    mechanisms = {(h["service"],h["cause"]) for h in ranked if h["state"]=="supported"}
    disputed = any((h["service"],h["cause"]) in mechanisms and h["against"] for h in ranked)
    if len(mechanisms)>1 or disputed:
        verdict = "ambiguous"
    elif mechanisms:
        verdict = "supported"
    elif any(h["state"]=="symptom" for h in ranked):
        verdict = "symptom"
    else:
        verdict = "insufficient"
    return dict(entries=r.entries,agents=r.agents,candidates=ranked,verdict=verdict,
                host=case["app"]=="host",at=case["opened"],authority=False)
