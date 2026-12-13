"""One local primary consumer; monotone claim epochs fence stale workers."""

from dataclasses import dataclass
import time

from .common import transaction

LEASE_SECONDS = 15


@dataclass(frozen=True)
class Claim:
    order_id: str
    owner: str
    epoch: int


def claim_next(path, owner, clock=time.time):
    with transaction(path) as db:
        now = clock()
        row = db.execute("SELECT seq,order_id,epoch FROM jobs WHERE finished=0 AND "
                         "(expires IS NULL OR expires<=?) ORDER BY seq LIMIT 1", (now,)).fetchone()
        if row is None:
            return None
        db.execute("UPDATE jobs SET owner=?,expires=?,epoch=epoch+1 WHERE seq=?",
                   (owner, now+LEASE_SECONDS, row["seq"]))
        return Claim(row["order_id"], owner, row["epoch"]+1)


def renew(path, claim, clock=time.time):
    with transaction(path) as db:
        now = clock()
        return db.execute("UPDATE jobs SET expires=? WHERE order_id=? AND owner=? AND epoch=? "
                          "AND finished=0 AND expires>?", (now+LEASE_SECONDS, claim.order_id, claim.owner,
                                                         claim.epoch, now)).rowcount == 1


def complete_once(path, claim, clock=time.time):
    with transaction(path) as db:
        now = clock()
        changed = db.execute("UPDATE jobs SET finished=1 WHERE order_id=? AND owner=? AND epoch=? "
                             "AND finished=0 AND expires>?", (claim.order_id, claim.owner, claim.epoch, now))
        if changed.rowcount != 1:
            return False
        db.execute("UPDATE orders SET status='completed',completed_at=? WHERE id=?", (now, claim.order_id))
        db.execute("INSERT INTO receipts(order_id,stage,at) VALUES(?,'completed',?)", (claim.order_id, now))
    return True


def primary(path, stop, service_time=lambda: .5):
    while not stop.is_set():
        claim = claim_next(path, "primary")
        if claim is None:
            stop.wait(.1)
        elif not stop.wait(service_time()):
            complete_once(path, claim)
