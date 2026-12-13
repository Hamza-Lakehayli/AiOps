"""One local standby, with no command parser and no authority to mint permits."""

import time
import uuid

import httpx

from .worker import claim_next,complete_once


class Standby:
    def __init__(self,path,client,token,*,clock=time.monotonic,wall=time.time):
        self.path,self.client = path,client
        self.auth = {"authorization":"Bearer "+token}
        self.clock,self.wall = clock,wall
        self.session = uuid.uuid4().hex
        self.permit = None
        self.highest = 0
        self.deadline = self.last_contact = self.last_claim = -float("inf")

    def _exchange(self,endpoint):
        body = {"session":self.session}
        if self.permit:
            body.update(permit=self.permit["permit"],epoch=self.permit["epoch"])
        result = self.client.post("/internal/standby/"+endpoint,headers=self.auth,json=body)
        result.raise_for_status()
        return result.json()

    def release(self):
        try:
            if self.permit:
                self._exchange("release")
        except (httpx.HTTPError,ValueError):
            pass
        finally:
            self.permit = None

    def step(self,stop):
        if stop.is_set():
            self.release()
            return False
        if self.permit and (self.clock()>=self.deadline or self.clock()-self.last_contact>=10):
            self.release()
            return False
        before = self.clock()
        try:
            answer = self._exchange("renew" if self.permit else "claim")
            grant = answer.get("grant")
            if not grant or set(grant)!={"permit","epoch","expires","session"} or grant["session"]!=self.session:
                self.release()
                return False
            ttl = grant["expires"]-self.wall()
            if not 0<ttl<=300 or self.clock()-before>=10:
                self.release()
                return False
            if self.permit:
                if self.permit!=grant:
                    self.release()
                    return False
            else:
                if grant["epoch"]<=self.highest:
                    return False
                self.highest = grant["epoch"]
                self.permit = grant
                self.deadline = before+ttl
            self.last_contact = before
        except (httpx.HTTPError,ValueError,TypeError,KeyError,AttributeError):
            self.release()
            return False
        if stop.is_set() or self.clock()>=self.deadline or self.clock()-self.last_claim<.5:
            return False
        job = claim_next(self.path,"standby-"+str(self.highest))
        if not job:
            return False
        self.last_claim = self.clock()
        # A claimed order is finished once or returned by the normal job expiry.
        if stop.wait(.5):
            return False
        return complete_once(self.path,job)

    def run(self,stop):
        try:
            while not stop.is_set():
                if not self.step(stop):
                    stop.wait(.5 if self.permit else 1)
        finally:
            self.release()


if __name__=="__main__":
    import argparse
    from threading import Event
    from ops7.profile import check,load_profile

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("command",choices=["run"])
    parser.parse_args()
    cfg = load_profile()
    check(cfg)
    if cfg.requested_mode=="observe" or not (cfg.home/"orders.sqlite").is_file():
        raise SystemExit("Standby unavailable: observation mode or missing order service")
    with httpx.Client(base_url="http://127.0.0.1:8770",timeout=2,trust_env=False) as api:
        Standby(cfg.home/"orders.sqlite",api,cfg.credential("standby")).run(Event())
