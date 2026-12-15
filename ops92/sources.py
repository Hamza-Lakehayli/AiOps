"""Local candidates and byte-addressed file delivery. No remote discovery."""

from collections import Counter
from contextlib import closing
from hashlib import sha256
import json
import os
from pathlib import Path
import sqlite3
import time

import psutil
import yaml

from ops84.extract import fingerprint
from .envelope import prepare


def discover(policy,*,processes=(),compose=None,exporters=()):
    """Return registered names only. Matching metadata never authorizes a new source."""
    candidates = Counter()
    for name in processes:
        if isinstance(name,str):
            candidates["process",name.lower().removesuffix(".exe"),None] += 1
    if compose is not None:
        with Path(compose).open("rb") as stream:
            raw = stream.read(1024*1024+1)
        if len(raw)>1024*1024:
            raise ValueError("Manifest too large")
        for name,spec in yaml.safe_load(raw)["services"].items():
            image = spec.get("image","") if isinstance(spec,dict) else ""
            tag = image.rpartition(":")[2] if isinstance(image,str) and ":" in image and "@" not in image else None
            candidates["compose",name,tag] += 1
    for item in exporters:
        if (item.get("namespace")==policy["namespace"] and item.get("read_only") is True
                and isinstance(item.get("service"),str) and isinstance(item.get("version"),str)):
            candidates["exporter",item["service"],item["version"]] += 1
    result = []
    for name,node in policy["nodes"].items():
        if not node.get("version"):
            continue
        for kind in ("process","compose","exporter"):
            matches = [(release,n) for (source,service,release),n in candidates.items()
                       if source==kind and service==name]
            if matches:
                status = ("ambiguous" if sum(n for _,n in matches)>1 else
                          "version_match" if matches[0][0]==node["version"] else "candidate")
                result.append(dict(source=kind,service=name,version=node["version"],status=status,authority=False))
    return result


def local_candidates(policy,compose=None):
    names = (p.info["name"] for p in psutil.process_iter(["name"]))
    return discover(policy,processes=names,compose=compose)


def masked(policy,service,message,uid,at):
    record = dict(namespace=policy["namespace"],service=service,version=policy["nodes"][service]["version"],
                  at=at,id=uid,message=message)
    data = prepare(policy,record,None,None,at)
    record["message"] = data["shape"] or "<*>"
    if data["code"]:
        record["code"] = data["code"]
    return record


def _anchor(stream,offset):
    size = min(offset,256)
    stream.seek(offset-size)
    return sha256(stream.read(size)).hexdigest()


class FileTail:
    """One durable, masked in-flight line per scoped file, including the original time."""
    def __init__(self,path,policy,service,db_path,clock=time.time):
        self.path,self.policy,self.service = Path(path),policy,service
        self.clock = clock
        self.source = fingerprint([fingerprint(policy),service,str(self.path.absolute())])
        self.db = Path(db_path)
        self.db.parent.mkdir(parents=True,exist_ok=True)
        with closing(sqlite3.connect(self.db)) as db,db:
            db.execute("CREATE TABLE IF NOT EXISTS tails(source TEXT PRIMARY KEY,body TEXT NOT NULL)")
            if not self._load(db):
                with self._open() as stream:
                    info = os.fstat(stream.fileno())
                    self._save(db,dict(inode=info.st_ino,device=info.st_dev,generation=0,offset=info.st_size,
                                       anchor=_anchor(stream,info.st_size),pending=None))

    def _open(self):
        if self.path.is_symlink() or not self.path.is_file():
            raise ValueError("Expected regular local log")
        return self.path.open("rb")

    def _load(self,db):
        row = db.execute("SELECT body FROM tails WHERE source=?",(self.source,)).fetchone()
        return json.loads(row[0]) if row else None

    def _save(self,db,state):
        db.execute("INSERT OR REPLACE INTO tails VALUES(?,?)",(self.source,json.dumps(state,allow_nan=False)))

    def next(self):
        with closing(sqlite3.connect(self.db)) as db,db:
            db.execute("BEGIN IMMEDIATE")
            state = self._load(db)
            if state["pending"]:
                return state["pending"]
            if not self.path.exists():
                return None
            with self._open() as stream:
                info = os.fstat(stream.fileno())
                offset = state["offset"]
                if ((info.st_dev,info.st_ino)!=(state["device"],state["inode"]) or info.st_size<offset
                        or _anchor(stream,offset)!=state["anchor"]):
                    state.update(inode=info.st_ino,device=info.st_dev,generation=state["generation"]+1,
                                 offset=0,anchor=_anchor(stream,0))
                    offset = 0
                    self._save(db,state)
                stream.seek(offset)
                line = stream.readline(4097)
                if len(line)>4096:
                    raise ValueError("Oversized line; cursor not advanced")
                if not line.endswith(b"\n"):
                    return None
                end = stream.tell()
                cursor = dict(source=self.source,generation=state["generation"],offset=offset,end=end)
                uid = fingerprint([self.source,state["generation"],offset])
                msg = line.decode("utf-8",errors="replace").strip()
                if not msg:
                    state.update(offset=end,anchor=_anchor(stream,end))
                else:
                    event = masked(self.policy,self.service,msg,uid,self.clock())
                    state["pending"] = dict(event=event,cursor=cursor,anchor=_anchor(stream,end))
                self._save(db,state)
                return state["pending"]

    def acknowledge(self,pending):
        with closing(sqlite3.connect(self.db)) as db,db:
            db.execute("BEGIN IMMEDIATE")
            state = self._load(db)
            if not pending or pending!=state["pending"]:
                raise ValueError("Cursor changed")
            state.update(offset=pending["cursor"]["end"],anchor=pending["anchor"],pending=None)
            self._save(db,state)
