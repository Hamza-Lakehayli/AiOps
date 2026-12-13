"""Optional asynchronous summarizer; cannot write incidents, pages or action state."""

from collections import Counter, OrderedDict
import json
from queue import Queue, Full
import re
from threading import Thread
from time import monotonic

import httpx

REASONS = {"local_capacity":"growing_backlog","dependency_slow":"high_latency",
           "change_related":"temporal_only","unknown":"insufficient"}


def local(payload,timeout):
    schema = {"type":"object","additionalProperties":False,"required":["cause","reason","references"],
              "properties":{"cause":{"type":"string","enum":[payload["cause"]]},
                            "reason":{"type":"string","enum":list(REASONS.values())},
                            "references":{"type":"array","maxItems":4,"items":{"type":"string"}}}}
    with httpx.Client(trust_env=False,timeout=timeout) as client:
        reply = client.post("http://127.0.0.1:11434/api/chat",json={
            "model":"qwen3.5:4b","stream":False,"think":False,"format":schema,
            "options":{"temperature":0,"seed":42,"num_predict":128},
            "messages":[{"role":"system","content":"Select the matching reason and cite only supplied support IDs."},
                        {"role":"user","content":json.dumps(payload)}]})
        reply.raise_for_status()
        return json.loads(reply.json()["message"]["content"])


def validate(reply,payload):
    if not isinstance(reply,dict) or set(reply)!={"cause","reason","references"}:
        return {"status":"invalid"}
    refs = reply["references"]
    if (reply["cause"]!=payload["cause"] or reply["reason"]!=REASONS[payload["cause"]]
            or not isinstance(refs,list) or len(refs)>4 or any(type(i)!=str for i in refs)
            or len(refs)!=len(set(refs)) or not set(refs)<=set(payload["support"])
            or (not refs and payload["cause"]!="unknown")):
        return {"status":"invalid"}
    return dict(status="valid",**reply)


class Advisor:
    def __init__(self,invoke=local,clock=monotonic):
        self.jobs = Queue(8)
        self.invoke,self.clock = invoke,clock
        self.counts = Counter()
        self.latest = OrderedDict()
        self.results = OrderedDict()
        Thread(target=self._run,daemon=True).start()

    def submit(self,key,revision,analysis):
        self.latest[key] = revision
        self.latest.move_to_end(key)
        if len(self.latest)>100:
            self.latest.popitem(last=False)
        cause = analysis["cause"]
        ids = analysis["support"]
        if cause not in REASONS or any(not re.fullmatch("[a-f0-9]{16}",x) for x in ids):
            self.counts["invalid"]+=1
            return False
        payload = {"cause":cause,"support":list(ids)}
        try:
            self.jobs.put_nowait((key,revision,self.clock()+30,payload))
            return True
        except Full:
            self.counts["overload"]+=1
            return False

    def _run(self):
        while True:
            key,revision,deadline,payload = self.jobs.get()
            try:
                remaining = deadline-self.clock()
                if remaining<=0:
                    raise TimeoutError()
                result = validate(self.invoke(payload,remaining),payload)
            except (TimeoutError,httpx.TimeoutException):
                result = {"status":"timeout"}
            except (ValueError,KeyError,TypeError):
                result = {"status":"invalid"}
            except Exception:
                result = {"status":"unavailable"}
            if self.clock()>deadline:
                result = {"status":"timeout"}
            if self.latest.get(key)!=revision:
                result = {"status":"historical"}
            self.counts[result["status"]]+=1
            self.results[key,revision] = result
            if len(self.results)>100:
                self.results.popitem(last=False)
            self.jobs.task_done()
