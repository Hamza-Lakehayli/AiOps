"""Experimental preview renderer for isolated, quota-checked shops only."""

from hashlib import sha256
import hmac
import json
import os
from pathlib import Path
import sqlite3
import time
from threading import Event,Thread

from shop.common import canonical,transaction
from shop.worker import claim_next,renew


PAGES = {"memory":20,"scratch":6,"queue":1,"healthy":1}
SCRATCH = Path("/scratch")
MEMORY = Path("/sys/fs/cgroup/memory.current")


def retry_busy(operation,*args):
    """Retry only a rolled-back database operation, never rendering or file writes."""
    for delay in (.05,.15,None):
        try:
            return operation(*args)
        except sqlite3.OperationalError as exc:
            if delay is None or getattr(exc,"sqlite_errorcode",0)&255 not in (sqlite3.SQLITE_BUSY,sqlite3.SQLITE_LOCKED):
                raise
            time.sleep(delay)


def commit_report(store,claim,report):
    """The shop claim fence and experimental output must commit as one unit."""
    with transaction(store) as db:
        now = time.time()
        changed = db.execute("UPDATE jobs SET finished=1 WHERE order_id=? AND owner=? AND epoch=? "
                             "AND finished=0 AND expires>?",(claim.order_id,claim.owner,claim.epoch,now))
        if changed.rowcount!=1:
            return False
        db.execute("INSERT INTO reports VALUES(?,?,?,?)",
                   (claim.order_id,report["order"],report["preview"],report["pages"]))
        if db.execute("UPDATE orders SET status='completed',completed_at=? WHERE id=? AND status='accepted'",
                      (now,claim.order_id)).rowcount!=1:
            raise RuntimeError("Missing accepted order")
        db.execute("INSERT INTO receipts(order_id,stage,at) VALUES(?,'completed',?)",(claim.order_id,now))
        return True


def load_payload(store,order_id):
    with transaction(store,write=False) as db:
        return json.loads(db.execute("SELECT payload FROM orders WHERE id=?",(order_id,)).fetchone()[0])


def render(payload,count):
    # Printable preview pages with a distinct order-derived header on every page.
    for index in range(count):
        line = canonical(dict(order=payload,page=index))+b"\n"
        yield (line*(65536//len(line)+1))[:65536]


class Renderer:
    def __init__(self,mode,root):
        self.mode = mode
        self.root = root
        self.pages = {}
        self.closed = set()
        self.streaming = False

    def stream(self):
        self.streaming = True
        self.pages.clear()
        for path in self.closed:
            if path.parent!=self.root or path.is_symlink():
                raise ValueError("Unowned scratch page")
            path.unlink()
        self.closed.clear()

    def report(self,payload):
        key = sha256(canonical(payload)).hexdigest()
        pages = render(payload,PAGES[self.mode])
        digest = sha256()
        if self.mode=="scratch" and not self.streaming:
            path = self.root/(key+".preview")
            with path.open("xb") as f:
                for page in pages:
                    f.write(page)
                    digest.update(page)
            self.closed.add(path)
        else:
            for i,page in enumerate(pages):
                if self.mode=="memory" and not self.streaming:
                    self.pages[key,i] = page
                digest.update(page)
        return dict(order=key,pages=PAGES[self.mode],preview=digest.hexdigest())

    def work(self,store,owner="primary"):
        claim = retry_busy(claim_next,store,owner)
        if not claim:
            return False
        payload = retry_busy(load_payload,store,claim.order_id)
        report = self.report(payload)
        if not retry_busy(renew,store,claim):
            raise RuntimeError("Lost worker claim")
        if self.mode=="queue":
            time.sleep(1)
        if not retry_busy(commit_report,store,claim,report):
            raise RuntimeError("Incomplete worker receipt")
        return True


def sample(renderer):
    fs = os.statvfs(SCRATCH)
    return dict(at=time.time(),memory=int(MEMORY.read_text()),scratch=(fs.f_blocks-fs.f_bfree)*fs.f_frsize,
                memory_limit=int(MEMORY.with_name("memory.max").read_text()),scratch_limit=fs.f_blocks*fs.f_frsize,
                streaming=renderer.streaming)


class Mailbox:
    """A short renewable heartbeat, one action and a non-renewable hard limit."""
    def __init__(self,renderer,store,token,target):
        self.renderer,self.store = renderer,store
        self.token,self.target = token,target
        self.action = self.run = self.changed = self.restored = None
        self.last = self.until = self.hard = 0
        self.stop = Event()
        self.extra = None
        self.processed = 0

    def restore(self,now):
        self.stop.set()
        self.renderer.streaming = False
        self.restored = now

    def consume(self,envelope,now):
        data = envelope["request"]
        if (self.restored is not None or not self.token or not self.target
                or not hmac.compare_digest(hmac.digest(self.token.encode(),canonical(data),"sha256").hex(),envelope["tag"])
                or data["target"]!=self.target or data["family"]!=self.renderer.mode
                or not self.last<data["sent"]<=now+.5 or now-data["sent"]>5):
            return False
        if self.action:
            if (self.action,self.run)!=(data["action"],data["run"]) or now>=self.until:
                return False
            if data["op"]=="restore":
                self.restore(now)
                return True
            if data["op"]!="heartbeat":
                return False
        else:
            if data["op"]!="apply" or data["family"] not in ("memory","scratch","queue"):
                return False
            self.action,self.run = data["action"],data["run"]
            self.hard = now+min(180,data["lease"])
            if self.renderer.mode=="queue":
                self.extra = Thread(target=self.reserve,daemon=True)
            else:
                self.renderer.stream()
            self.changed = now
        self.last = data["sent"]
        self.until = min(self.hard,now+8)
        if self.extra and self.extra.ident is None:
            self.extra.start()
        return True

    def reserve(self):
        while not self.stop.is_set() and time.time()<self.until:
            if self.renderer.work(self.store,"reserve"):
                self.processed += 1
            else:
                self.stop.wait(.05)

    def read(self,now):
        if self.action and not self.restored and now>=self.until:
            self.restore(now)
        path = self.store.with_suffix(".mailbox")
        if path.exists():
            current = path.with_suffix(".reading")
            path.replace(current)
            try:
                self.consume(json.loads(current.read_bytes()),now)
            except (ValueError,KeyError,TypeError):
                pass
            finally:
                current.unlink()

    def status(self):
        return dict(action=self.action,changed=self.changed,restored=self.restored,
                    reserve=bool(self.extra and self.extra.is_alive()),reserve_done=self.processed)


def run(store,mode):
    renderer = Renderer(mode,SCRATCH)
    limits = sample(renderer)
    if (limits["memory_limit"],limits["scratch_limit"])!=(256*2**20,64*2**20) or store!=Path("/store/orders.sqlite"):
        raise RuntimeError("Mandatory trial limits absent")
    mailbox = Mailbox(renderer,store,os.environ["TRIAL_TOKEN"],os.environ["TRIAL_SCOPE"])
    with transaction(store) as db:
        db.execute("CREATE TABLE reports(id TEXT PRIMARY KEY,digest TEXT,preview TEXT,pages INTEGER)")
    last = 0
    while True:
        mailbox.read(time.time())
        if time.monotonic()-last>=.4:
            tmp = store.with_suffix(".new")
            tmp.write_text(json.dumps(dict(sample(renderer),**mailbox.status())))
            tmp.replace(store.with_suffix(".json"))
            last = time.monotonic()
        if not renderer.work(store):
            time.sleep(.025)
