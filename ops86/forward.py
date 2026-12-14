"""Pipe current plain-text application output into one local, documented service."""

import argparse
from contextlib import nullcontext
from pathlib import Path
import re
import sys
import time
from uuid import uuid4

import httpx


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


def forward(client, key, service, source, follow):
    if not re.fullmatch(r"[a-z][a-z0-9_-]{0,39}",key):
        raise ValueError("Invalid application")
    response = client.get("/api/apps/"+key)
    response.raise_for_status()
    config = response.json()
    policy = config["policy"]
    node = policy["nodes"].get(service)
    if config["url"] or not node or not node["version"] or node["kind"] not in ("worker","service"):
        raise ValueError("Expected a documented service")
    for message in lines(source, follow):
        event = dict(namespace=policy["namespace"], service=service, version=node["version"],
                     at=time.time(), id=uuid4().hex, message=message)
        reply = client.post("/api/apps/"+key+"/events", json=event)
        reply.raise_for_status()
        print(reply.json()["status"], flush=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("key")
    parser.add_argument("service")
    parser.add_argument("--port", type=int, default=8790)
    parser.add_argument("--follow", type=Path)
    args = parser.parse_args()
    try:
        with (httpx.Client(base_url=f"http://127.0.0.1:{args.port}", headers={"X-AiOps":"live"},
                           follow_redirects=False, trust_env=False, timeout=5) as client,
              args.follow.open("rb") if args.follow else nullcontext(sys.stdin.buffer) as stream):
            forward(client, args.key, args.service, stream, bool(args.follow))
    except KeyboardInterrupt:
        pass
    except (httpx.HTTPError, ValueError, OSError, KeyError, TypeError):
        parser.exit(1, "Forwarding stopped. Verify the live console, document contract, file and service.\n")
