"""Local host measurements, bounded inbox tailing and explicit loopback HTTP probes."""

from collections import deque
import json
import os
from pathlib import Path
import platform
import re
import time
from urllib.parse import urlsplit

import httpx
import psutil


def endpoint(address):
    """Only a configured loopback GET without credentials, query or redirects."""
    target = urlsplit(address)
    if (target.scheme != "http" or target.hostname not in ("localhost", "127.0.0.1")
            or target.username is not None or target.password is not None or target.query or target.fragment
            or not target.port or not re.fullmatch(r"[/a-zA-Z0-9_.-]{0,160}", target.path)
            or ".." in target.path or any(c.isspace() for c in address)):
        raise ValueError("Adresse attendue : http://127.0.0.1:PORT/health")
    return f"http://127.0.0.1:{target.port}{target.path or '/'}"


def probe(url, client):
    client.cookies.clear()
    start = time.monotonic()
    try:
        with client.stream("GET", endpoint(url)) as response:
            status, error = response.status_code, None
    except httpx.TimeoutException:
        status, error = 504, "Délai de connexion dépassé"
    except httpx.HTTPError:
        status, error = 503, "Connexion impossible"
    return status, round((time.monotonic()-start)*1000, 2), error


class Host:
    def __init__(self):
        self.info = dict(name=platform.node(), system=platform.system()+" "+platform.release(),
                         cores=psutil.cpu_count(), boot=psutil.boot_time())
        self.previous = None
        self.processes = []
        self.samples = deque(maxlen=450)

    def sample(self):
        at = time.time()
        net = psutil.net_io_counters()
        cpu = psutil.cpu_percent()
        ram = psutil.virtual_memory()
        disk = psutil.disk_usage(Path.cwd().anchor or "/")
        incoming = outgoing = None
        if self.previous:
            previous, old = self.previous
            if net and old and at > previous:
                incoming = round(max(0, net.bytes_recv-old.bytes_recv)/(at-previous))
                outgoing = round(max(0, net.bytes_sent-old.bytes_sent)/(at-previous))
        point = dict(at=at, cpu=cpu if self.previous else None, ram=ram.percent, disk=disk.percent,
                     total_ram=ram.total, used_ram=ram.total-ram.available, used_disk=disk.used,
                     total_disk=disk.total, incoming=incoming, outgoing=outgoing)
        self.previous = at, net
        self.samples.append(point)
        if not self.processes or at-self.last_processes >= 10:
            processes = []
            for proc in psutil.process_iter(["pid","name","memory_info"]):
                data = proc.info
                if data["memory_info"] and data["name"]:
                    processes.append(dict(pid=data["pid"], name=data["name"], ram=data["memory_info"].rss))
            self.processes = sorted(processes, key=lambda p:-p["ram"])[:15]
            self.last_processes = at
        return point


class Inbox:
    """Never accept a file path from the network. Read new complete lines only."""
    def __init__(self, path):
        self.path = path
        self.partial = b""
        self.discard = False
        self.offset = 0
        self.inode = None
        if self.safe():
            info = path.stat()
            self.offset, self.inode = info.st_size, info.st_ino

    def safe(self):
        return (self.path.is_file() and not self.path.is_symlink()
                and self.path.resolve().parent == self.path.parent.resolve())

    def read(self):
        if not self.safe():
            return
        with self.path.open("rb") as stream:
            info = os.fstat(stream.fileno())
            if info.st_ino != self.inode or info.st_size < self.offset:
                self.offset, self.inode = 0, info.st_ino
                self.partial, self.discard = b"", False
            stream.seek(self.offset)
            for _ in range(200):
                chunk = stream.readline(16385)
                if not chunk:
                    break
                self.offset = stream.tell()
                if len(chunk)+len(self.partial) > 16384:
                    self.discard = True
                if not self.discard:
                    self.partial += chunk
                if chunk.endswith(b"\n"):
                    raw = b"" if self.discard else self.partial
                    self.partial, self.discard = b"", False
                    try:
                        yield json.loads(raw.decode("utf-8-sig"))
                    except (ValueError, RecursionError):
                        yield None


def forecast(points, field, threshold, now):
    """Experimental, advisory-only linear trend with two independent rising intervals."""
    values = [(p["at"],p[field]) for p in points if now-60 <= p["at"] <= now and p.get(field) is not None]
    return projection(values,field,threshold,now)


def covered(values, now):
    times = sorted({t for t,_ in values})
    if len(times)<6 or not 0<=now-times[-1]<=10 or times[-1]-times[0]<10:
        return False
    return all(b-a<=10 for a,b in zip(times,times[1:]))


def projection(values, field, threshold, now):
    values = sorted(dict(values).items())
    if not covered(values,now):
        return None
    a, mid, b = values[0], values[len(values)//2], values[-1]
    if b[1]<=values[-3][1] or b[1]<values[-2][1]:
        return None
    if not a[1] < mid[1] < b[1] < threshold or b[1] < threshold*.5:
        return None
    eta = (threshold-b[1])*(b[0]-a[0])/(b[1]-a[1])
    if not 0 < eta <= 180:
        return None
    return dict(field=field, threshold=threshold, value=b[1], eta_s=round(eta, 1), at=b[0],
                band="imminent" if eta <= 60 else "near", authority=False)
