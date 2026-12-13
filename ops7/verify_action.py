"""Independent, signed service checks, never an avoided-incident counter."""

import hmac
import json
from math import isfinite

from .store import encode


def read_summary(path,key,now):
    try:
        raw = json.loads(path.read_bytes())
        value = raw["summary"]
        expected = hmac.digest(key.encode(),encode(value),"sha256").hex()
        if not hmac.compare_digest(expected,raw["tag"]) or not 0<=now-value["at"]<10:
            return None
        return value
    except (OSError,ValueError,TypeError,KeyError):
        return None


def post_check(before,after,elapsed):
    fields = ("pending","completed","error_rate","latency_ms","available")
    if any(not row or any(type(row.get(k)) not in (float,int) or not isfinite(row[k]) or row[k]<0
                          for k in fields) or row["available"]!=1 for row in (before,after)):
        return "inconclusive"
    if after["error_rate"]>before["error_rate"] or after["latency_ms"]>before["latency_ms"]:
        return "worse"
    if elapsed<60:
        return "monitoring"
    if after["pending"]==0 or (after["completed"]>before["completed"] and after["pending"]<before["pending"]):
        return "improved"
    return "no_improvement"
