"""Stream the pinned Loghub archive into separate event and label tables."""

import hashlib
import json
import sqlite3
import zipfile
from collections import Counter
from contextlib import closing
from datetime import datetime, timezone

SHA256 = "d67fd82a711aea0157a9b83175892c6ee60e384a2ddf5bc51f39118453816da8"


def parse_bgl_line(raw, line_no):
    fields = raw.decode("utf-8", errors="replace").split(maxsplit=9)
    if len(fields) < 9:
        raise ValueError("short_header")
    marker, epoch, _, location, _, _, _, component, level = fields[:9]
    try:
        ts = int(epoch)
    except ValueError:
        raise ValueError("bad_epoch") from None
    key = f"bgl:{line_no}"
    message = fields[9].strip() if len(fields) == 10 else ""
    return (key, ts, location, level, component, message), (
        (key, ts, location, marker) if marker != "-" else None
    )


def write_json(path, data):
    tmp = path.with_suffix(path.suffix + ".tmp")
    tmp.write_text(json.dumps(data, ensure_ascii=False, indent=2, allow_nan=False) + "\n", encoding="utf-8")
    tmp.replace(path)


def profile_archive(archive, out):
    with archive.open("rb") as stream:
        checksum = hashlib.file_digest(stream, "sha256").hexdigest()
    if checksum != SHA256:
        raise ValueError(f"Unexpected BGL ZIP SHA-256: {checksum}")
    out.mkdir(parents=True, exist_ok=True)
    tmp = out / "bgl.sqlite.tmp"
    if tmp.exists():
        raise ValueError(f"Incomplete profile file exists: {tmp}; use a different output directory.")
    locations, levels, rejects, markers = set(), Counter(), Counter(), Counter()
    total = empty = decreases = 0
    first = last = previous = None
    with closing(sqlite3.connect(tmp)) as db, zipfile.ZipFile(archive) as z:
        db.executescript("""
            CREATE TABLE events(event_id TEXT, ts INTEGER, location TEXT, level TEXT, component TEXT, message TEXT);
            CREATE TABLE labels(event_id TEXT, ts INTEGER, location TEXT, category TEXT);
        """)
        events, labels = [], []

        def flush():
            db.executemany("INSERT INTO events VALUES (?,?,?,?,?,?)", events)
            db.executemany("INSERT INTO labels VALUES (?,?,?,?)", labels)
            events.clear()
            labels.clear()

        with z.open("BGL.log") as stream:
            for total, raw in enumerate(stream, 1):
                try:
                    event, label = parse_bgl_line(raw, total)
                except ValueError as exc:
                    rejects[str(exc)] += 1
                    continue
                _, ts, location, level, _, message = event
                locations.add(location)
                levels[level] += 1
                empty += not message
                decreases += previous is not None and ts < previous
                first = ts if first is None else min(first, ts)
                last = ts if last is None else max(last, ts)
                previous = ts
                events.append(event)
                if label:
                    labels.append(label)
                    markers[label[-1]] += 1
                if len(events) == 25_000:
                    flush()
        flush()
        db.execute("CREATE INDEX lookup_events ON events(location,ts,event_id)")
        db.execute("CREATE INDEX lookup_labels ON labels(location,ts,event_id)")
        db.commit()
    tmp.replace(out / "bgl.sqlite")
    fmt = lambda ts: datetime.fromtimestamp(ts, timezone.utc).isoformat()
    profile = {
        "lines": total, "alerts": sum(markers.values()), "empty_messages": empty,
        "locations": len(locations), "rejected": dict(rejects), "out_of_order_seconds": decreases,
        "first_ts": first, "last_ts": last, "first_utc": fmt(first), "last_utc": fmt(last),
        "severity_counts": dict(levels), "alert_category_counts": dict(markers),
    }
    write_json(out / "profile.json", profile)
    write_json(out / "manifest.json", {
        "source": "Loghub BGL", "archive_sha256": checksum, "member": "BGL.log",
        "citation": "Oliner & Stearley, DSN 2007; Loghub, Zhu et al., ISSRE 2023",
        "source_url": "https://zenodo.org/records/8196385",
        "target": "bgl_future_alert_episode", "entity_kind": "BGL component location",
        "parser_version": "bgl-v1",
    })
    return profile
