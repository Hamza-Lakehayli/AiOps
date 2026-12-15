"""Single-use capabilities scoped to one disposable protected worker only."""

import argparse
import hmac
from pathlib import Path
from secrets import token_hex
from tempfile import TemporaryDirectory
import time

from shop.common import canonical
from .observe import Shadow
from .stack import pair
from .workload import measure,send
from .witness import verdict


def message(secret,scope,uid,action,family,op,lease,now):
    if op not in ("apply","restore","heartbeat") or family not in ("memory","scratch","queue") or not 0<lease<=180:
        raise ValueError("Invalid lab operation")
    request = dict(target=scope,run=uid,action=action,family=family,op=op,lease=lease,sent=now)
    return dict(request=request,tag=hmac.digest(secret.encode(),canonical(request),"sha256").hex())


class Protection(Shadow):
    def __init__(self,home,arms,protected,enabled=True):
        super().__init__(home,arms)
        self.protected = protected
        self.enabled = enabled
        self.action = None
        self.release = False
        self.history = []
        self.last_done = None
        self.plateau = self.idle = None
        self.setup = None
        self.stopped = False
        self.last_progress = None
        self.reserve_done = 0

    def stop(self):
        self.stopped = self.release = True
        if self.action:
            self.action["cancelled"] = True

    def notify(self,arm,proc,op):
        action = self.action
        envelope = message(arm.env["TRIAL_TOKEN"],arm.name,action["run"],action["id"],action["family"],
                           op,action["lease"],time.time())
        send(proc,envelope)
        if proc.stdout.readline().strip()!="queued":
            raise RuntimeError("Mailbox unavailable")

    def __call__(self,run,i,arm,t,frame,proc):
        super().__call__(run,i,arm,t,frame,proc)
        if i!=self.protected or not self.enabled:
            return
        target = self.targets[i]
        now = run.elapsed()
        if target.exit or target.identity!=arm.identity or not 0<=now-frame["measured"]<=5:
            self.release = True
            if self.action and not self.action["restored"]:
                self.action["cancelled"] = True
            return
        if self.action is None:
            if self.release:
                return
            risk = None
            for resource in ("memory","scratch"):
                risk = target.watch.current(arm.identity,resource+"_pct",now)
                if risk:
                    family,lease = resource,180
                    break
            if not risk:
                reserve = target.reserve
                if not reserve or reserve["eta"]<=30 or target.monitor.active:
                    self.setup = None
                    return
                if t%5:
                    return
                if self.setup is None:
                    self.setup = now
                    self.history.append(("setup",now))
                if now-self.setup<30 or not 0<=now-target.now<=5:
                    return
                family,lease = "queue",min(180,reserve["worker_seconds"])
            self.action = dict(run=run.uid,id=token_hex(16),identity=arm.identity,family=family,
                               warning=target.now if risk else self.setup,requested=run.elapsed(),lease=lease,
                               trigger=risk["value"] if risk else frame["oldest"],relief=False,restored=False,
                               completed=frame["completed"],effective=None)
            self.history.append(("requested",self.action["requested"]))
            self.notify(arm,proc,"apply")
            return
        a = self.action
        if a["run"]!=run.uid or a["identity"]!=arm.identity:
            raise ValueError("Mismatched assignment")
        if frame["action"]!=a["id"]:
            if now-a["requested"]>5:
                self.release = True
                a["cancelled"] = True
            return
        if frame["restored"]:
            if not a["restored"] and not frame["streaming"] and not frame["reserve"]:
                a["restored"] = True
                a["restored_at"] = now
                self.history.append(("restored",now))
            return
        if not (frame["streaming"] or frame["reserve"]):
            return
        if a["effective"] is None:
            a["effective"] = now
            self.last_progress = now
            self.history.append(("acknowledged",now))
        if a["family"]=="queue":
            if frame["reserve_done"]>self.reserve_done:
                self.reserve_done = frame["reserve_done"]
                self.last_progress = now
                if not a["relief"] and frame["oldest"]<=.8*a["trigger"]:
                    self.history.append(("relief",now))
                    a["relief"] = True
            elif now-self.last_progress>=10 and frame["accepted"]>frame["completed"]:
                self.release = True
                a["cancelled"] = True
        else:
            used = 100*frame[a["family"]]/frame[a["family"]+"_limit"]
            if used<90 and frame["completed"]>a["completed"]:
                if self.plateau is None:
                    self.plateau = (now,frame["completed"])
                if used<=.8*a["trigger"] or (now-self.plateau[0]>=30 and frame["completed"]>self.plateau[1]):
                    if not a["relief"]:
                        self.history.append(("relief",now))
                    a["relief"] = True
            else:
                self.plateau = None
        if frame["completed"]==frame["accepted"]==self.last_done:
            if self.idle is None:
                self.idle = now
            if now-self.idle>=6:
                self.release = True
        else:
            self.idle = None
        self.last_done = frame["completed"]
        self.notify(arm,proc,"restore" if self.release else "heartbeat")


def smoke():
    verified = []
    for mode in ("memory","scratch"):
        with TemporaryDirectory() as tmp,pair(mode) as (arms,index):
            control = Protection(Path(tmp),arms,index)
            run,records = measure(arms,4100 if mode=="scratch" else 4104,[i/2 for i in range(240)],185,control)
            records[index]["action"] = control.action
            keys = [arms[i].env["SIGNING"] for i in (1-index,index)]
            print(mode,control.history,[(r["exit_at"],r["oom"],r["enospc"],len(r["outputs"])) for r in records],flush=True)
            try:
                result = verdict(run,records[1-index],records[index],keys,mode)
            except ValueError as exc:
                result = f"hold: {exc}"
            print(mode,result,flush=True)
            for arm,r in zip(arms,records):
                if r["exit_code"] and not r["oom"] and not r["enospc"]:
                    lines = arm.compose("logs","--tail","30","worker").splitlines()
                    print("Unclassified worker error types:",[s.split("|")[-1].split(":")[0][:80]
                          for s in lines if "Error:" in s],flush=True)
            verified.append(control.action and control.action["restored"] and control.action["relief"])
    if not all(verified):
        raise RuntimeError("Mode transition not verified")


if __name__=="__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--smoke",action="store_true",required=True)
    parser.parse_args()
    smoke()
