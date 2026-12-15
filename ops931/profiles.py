"""Local profile assembly. Imported descriptions are never network targets."""

from contextlib import closing
from copy import deepcopy
from hashlib import sha256
import json
import re
import sqlite3
from uuid import uuid4

import httpx
import yaml

from ops84.extract import fingerprint
from ops811.sources import MAX_FILE,MAX_PASSAGES,operations
from ops86.agent import endpoint,probe
from ops86.monitor import MAX_APPS
from ops93.history import HistoryMonitor


def documents(paths,namespace,compiler):
    """Keep API metadata separate from the documented deployment contract."""
    other,apis = [],[]
    for path in paths:
        if path.suffix.lower() not in (".json",".yaml",".yml"):
            other.append(path)
            continue
        raw = path.read_bytes()
        if len(raw)>MAX_FILE:
            raise ValueError("size")
        spec = json.loads(raw) if path.suffix.lower()==".json" else yaml.safe_load(raw)
        if not isinstance(spec,dict):
            raise ValueError("document")
        if "openapi" not in spec:
            other.append(path)
            continue
        info = spec["info"]
        title,version = info["title"],info["version"]
        if not all(isinstance(v,str) and 0<len(v.strip())<=128 for v in (title,version)):
            raise ValueError("metadata")
        routes,critical = [],[]
        for op,_ in operations(spec):
            if len(routes)>=MAX_PASSAGES or not re.fullmatch(r"[A-Z]+ /[\w./{}:~-]{0,250}",op):
                raise ValueError("operation")
            routes.append(op)
            method,route = op.split(" ",1)
            if spec["paths"][route][method.lower()].get("x-aiops-critical") is True:
                critical.append(op)
        apis.append(dict(file=path.name,sha256=sha256(raw).hexdigest(),title=title,
                         document_version=version,operations=routes))
        if critical:
            apis[-1]["critical"] = critical
    if not apis:
        return compiler(other,namespace)
    if len(apis)!=1:
        raise ValueError("one_spec")
    if other:
        policy = compiler(other,namespace)
    else:
        # Let the existing compiler validate the namespace and provide defaults.
        seed = paths[0].with_suffix(".md")
        seed.write_text("Service placeholder",encoding="utf8")
        policy = compiler([seed],namespace)
        for k in ("nodes","references","required"):
            policy[k].clear()
        policy["gaps"] = []
    policy["api_document"] = apis[0]
    return policy


def assemble(base,data):
    policy = deepcopy(base)
    spec = policy.get("api_document")
    if not spec and (data.service or data.release or data.api_version):
        raise ValueError("without_spec")
    if spec:
        service = data.service
        if not service:
            policy["gaps"].append(dict(reason="mapping_required"))
        else:
            node = policy["nodes"].setdefault(service,dict(kind="service",version=None,refs=[]))
            if node["kind"]!="service" or (data.release and node["version"] not in (None,data.release)):
                raise ValueError("release_conflict")
            node["version"] = data.release or node["version"]
            spec.update(service=service,release=node["version"],api_version=data.api_version)
            policy["required"].setdefault(service,[])
            if not node["version"]:
                policy["gaps"].append(dict(reason="mapping_required"))
            else:
                policy["gaps"] = [g for g in policy["gaps"] if not
                                  (g.get("node")==service and g["reason"]=="undocumented_version")]
            for operation in spec["operations"]:
                doc = dict(file=spec["file"],sha256=spec["sha256"])
                ref = fingerprint([doc,operation,operation])
                policy["references"][ref] = dict(doc,locator=operation,statement=operation)
                policy["endpoints"].append(dict(kind="endpoint",node=service,operation=operation,ref=ref))
                if operation in spec.get("critical",[]):
                    policy["endpoints"][-1]["critical"] = True
    if data.url:
        policy["health_probe"] = dict(url=endpoint(data.url),threshold=data.threshold)
    if data.timeout_ms:
        if not spec or not data.service:
            raise ValueError("missing_mapping")
        if "duration_ms" in policy["required"][data.service] and any(
                r["metric"]=="timeout" and r["service"]==data.service for r in policy["checks"]):
            raise ValueError("duplicate_timeout")
        statement = f"Request timeout: {data.timeout_ms} ms"
        source = dict(file="configuration-locale",sha256=fingerprint(statement))
        ref = fingerprint([source,data.service,statement])
        policy["references"][ref] = dict(source,locator=data.service,statement=statement)
        policy["checks"].append(dict(service=data.service,metric="timeout",field="duration_ms",
            threshold=data.timeout_ms,breach=">=",minimum=1,window_s=30,refs=[ref]))
        fields = policy["required"][data.service]
        if "duration_ms" not in fields:
            fields.append("duration_ms")
    gaps = policy["gaps"]
    gaps[:] = [g for g in gaps if g["reason"]!="no_runnable_checks" and not
               (g["reason"]=="no_documented_checks" and policy["required"].get(g["node"]))]
    runnable = any(policy["nodes"][s]["version"] and fields for s,fields in policy["required"].items())
    if not runnable:
        mapped = any(policy["nodes"][s]["version"] for s in policy["required"])
        gaps.append(dict(reason="probe_only_coverage" if data.url and mapped else "no_runnable_checks"))
    if any(g["reason"]=="mapping_required" for g in gaps) and not any(
            g["reason"]=="no_runnable_checks" for g in gaps):
        gaps.append(dict(reason="no_runnable_checks"))
    return policy


class ProfileMonitor(HistoryMonitor):
    def __init__(self,*args,**kwargs):
        super().__init__(*args,**kwargs)
        with closing(sqlite3.connect(self.db)) as db,db:
            db.executescript("""
                CREATE TABLE IF NOT EXISTS drafts(key TEXT PRIMARY KEY, revision TEXT, settings TEXT, base TEXT);
                CREATE TRIGGER IF NOT EXISTS activate_draft AFTER INSERT ON apps BEGIN
                    DELETE FROM drafts WHERE key=NEW.key;
                END;
            """)

    def draft(self,key):
        with closing(sqlite3.connect(self.db)) as db:
            row = db.execute("SELECT revision,base FROM drafts WHERE key=?",(key,)).fetchone()
            return dict(revision=row[0],base=json.loads(row[1])) if row else None

    def save_draft(self,data,base):
        if data.key in ("host","shop","aiops") or data.key in self.apps or not data.name.strip():
            raise ValueError("key")
        settings = {k:getattr(data,k) for k in ("key","name","namespace","url","threshold",
                    "service","release","api_version","timeout_ms","discover")}
        body = json.dumps(base,allow_nan=False)
        if len(body)>1024*1024:
            raise ValueError("size")
        revision = uuid4().hex
        with closing(sqlite3.connect(self.db)) as db,db:
            if not data.revision and db.execute("SELECT count(*) FROM drafts").fetchone()[0]>=MAX_APPS:
                raise ValueError("capacity")
            db.execute("INSERT OR REPLACE INTO drafts VALUES(?,?,?,?)",
                       (data.key,revision,json.dumps(settings),body))
        return dict(status="draft",revision=revision,authority=False)

    def discard(self,key,revision):
        with self.lock,closing(sqlite3.connect(self.db)) as db,db:
            return db.execute("DELETE FROM drafts WHERE key=? AND revision=?",(key,revision)).rowcount

    def sample_app(self,app):
        super().sample_app(app)
        config = app.policy.get("health_probe")
        if not config:
            return
        # A companion probe has its own status. It cannot confirm, resolve
        # or train on behalf of the service's real traffic.
        with app.transport:
            if self.apps.get(app.key) is not app:
                return
            if app.client is None:
                app.client = httpx.Client(trust_env=False,follow_redirects=False,timeout=1.5)
            status,ms,error = probe(config["url"],app.client)
        with self.lock:
            app.health = dict(at=self.clock(),status=None if error else status,duration_ms=ms,error=error,
                              state="error" if error or status>=400 or ms>=config["threshold"] else "ok")

    def snapshot(self):
        with self.lock:
            result = super().snapshot()
            for item in result["apps"]:
                app = self.apps[item["key"]]
                if "health_probe" in app.policy:
                    health = getattr(app,"health",dict(state="waiting"))
                    if "at" in health and not 0<=result["at"]-health["at"]<=10:
                        health = dict(health,state="stale")
                    item["health"] = health
            with closing(sqlite3.connect(self.db)) as db:
                result["drafts"] = [dict(json.loads(s),revision=r) for s,r in
                                    db.execute("SELECT settings,revision FROM drafts ORDER BY key")]
            return result
