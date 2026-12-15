"""Pipe current plain-text application output into one local, documented service."""

import argparse
from pathlib import Path
import re
import sys
import time
from uuid import uuid4

import httpx

from ops92.sources import FileTail,local_candidates,masked


def lines(source, follow):
    if follow:
        source.seek(0, 2)
    pending = b""
    discard = False
    while True:
        chunk = source.readline(4097)
        if not chunk and follow:
            time.sleep(.2)
            continue
        if not chunk and not pending and not discard:
            return
        if len(pending)+len(chunk) > 4096:
            discard = True
        if not discard:
            pending += chunk
        if chunk and not chunk.endswith(b"\n"):
            continue
        if discard:
            print("Oversized log skipped.", file=sys.stderr)
        elif pending.strip():
            yield pending.decode("utf-8", errors="replace").strip()
        pending, discard = b"", False


def forward(client, key, service, source, follow,*,cursor_db=None,discover=False,compose=None):
    if not re.fullmatch(r"[a-z][a-z0-9_-]{0,39}",key):
        raise ValueError("Invalid application")
    response = client.get("/api/apps/"+key)
    response.raise_for_status()
    config = response.json()
    policy = config["policy"]
    node = policy["nodes"].get(service)
    if config["url"] or not node or not node["version"] or node["kind"] not in ("worker","service"):
        raise ValueError("Expected a documented service")
    if discover:
        import json
        print(json.dumps(local_candidates(policy,compose),ensure_ascii=False))
        return
    if follow and isinstance(source,Path):
        tail = FileTail(source,policy,service,cursor_db or Path("artifacts/v92/forward.sqlite"))
        while True:
            pending = tail.next()
            if not pending:
                time.sleep(.2)
                continue
            if config.get("transport")=="kafka":
                reply = client.post("/api/apps/"+key+"/forward",
                                    json=dict(event=pending["event"],cursor=pending["cursor"]))
            else:
                reply = client.post("/api/apps/"+key+"/events",json=pending["event"])
            if reply.status_code!=422 or reply.json().get("detail")!="duplicate":
                reply.raise_for_status()
            tail.acknowledge(pending)
            print(reply.json().get("status","duplicate"),flush=True)
    for message in lines(source, follow):
        event = masked(policy,service,message,uuid4().hex,time.time())
        reply = client.post("/api/apps/"+key+"/events", json=event)
        reply.raise_for_status()
        print(reply.json()["status"], flush=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("key")
    parser.add_argument("service")
    parser.add_argument("--port", type=int, default=8790)
    parser.add_argument("--follow", type=Path)
    parser.add_argument("--discover",action="store_true")
    parser.add_argument("--compose",type=Path)
    args = parser.parse_args()
    try:
        with httpx.Client(base_url=f"http://127.0.0.1:{args.port}", headers={"X-AiOps":"live"},
                          follow_redirects=False, trust_env=False, timeout=5) as client:
            forward(client,args.key,args.service,args.follow or sys.stdin.buffer,bool(args.follow),
                    discover=args.discover,compose=args.compose)
    except KeyboardInterrupt:
        pass
    except (httpx.HTTPError, ValueError, OSError, KeyError, TypeError):
        parser.exit(1, "Forwarding stopped. Verify the live console, document contract, file and service.\n")
