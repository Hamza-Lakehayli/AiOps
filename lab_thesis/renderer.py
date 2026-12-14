"""Experimental preview renderer for isolated, quota-checked shops only."""

from hashlib import sha256
import json
import os
from pathlib import Path
import time

from shop.common import canonical,transaction
from shop.worker import claim_next,complete_once,renew


PAGES = {"memory":20,"scratch":6,"queue":1,"healthy":1}
SCRATCH = Path("/scratch")
MEMORY = Path("/sys/fs/cgroup/memory.current")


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
        claim = claim_next(store,owner)
        if not claim:
            return False
        with transaction(store,write=False) as db:
            payload = json.loads(db.execute("SELECT payload FROM orders WHERE id=?",(claim.order_id,)).fetchone()[0])
        report = self.report(payload)
        if not renew(store,claim):
            raise RuntimeError("Lost worker claim")
        if self.mode=="queue":
            time.sleep(1)
        with transaction(store) as db:
            db.execute("INSERT INTO reports VALUES(?,?,?,?)",
                       (claim.order_id,report["order"],report["preview"],report["pages"]))
        if not complete_once(store,claim):
            raise RuntimeError("Incomplete worker receipt")
        return True


def sample(renderer):
    fs = os.statvfs(SCRATCH)
    return dict(at=time.time(),memory=int(MEMORY.read_text()),scratch=(fs.f_blocks-fs.f_bfree)*fs.f_frsize,
                memory_limit=int(MEMORY.with_name("memory.max").read_text()),scratch_limit=fs.f_blocks*fs.f_frsize,
                streaming=renderer.streaming)


def run(store,mode):
    renderer = Renderer(mode,SCRATCH)
    limits = sample(renderer)
    if (limits["memory_limit"],limits["scratch_limit"])!=(256*2**20,64*2**20) or store!=Path("/store/orders.sqlite"):
        raise RuntimeError("Mandatory trial limits absent")
    with transaction(store) as db:
        db.execute("CREATE TABLE reports(id TEXT PRIMARY KEY,digest TEXT,preview TEXT,pages INTEGER)")
    last = 0
    while True:
        if time.monotonic()-last>=.4:
            tmp = store.with_suffix(".new")
            tmp.write_text(json.dumps(sample(renderer)))
            tmp.replace(store.with_suffix(".json"))
            last = time.monotonic()
        if not renderer.work(store):
            time.sleep(.025)
