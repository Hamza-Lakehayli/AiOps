from contextlib import closing
import json
import sqlite3

import pytest
from logml_demo.continuous import manifest,iter_range


def source(root,rows=None,end=186):
    (root/"splits.json").write_text(json.dumps(dict(bounds=dict(test=[60,end]),cohort_percent=5)))
    with closing(sqlite3.connect(root/"bgl.sqlite")) as db,db:
        db.execute("CREATE TABLE events(event_id,ts,location,level,component,message)")
        rows = rows or [("old",59,"a"),("b",60,"b"),("a",60,"a"),("c",120,"a"),("d",185,"c"),("end",186,"c")]
        db.executemany("INSERT INTO events VALUES(?,?,?,'NEW','x',null)",rows)
    return root


def test_read_only_boundaries_unique_ids_and_resume(tmp_path):
    root = source(tmp_path)
    s = manifest(root)
    assert (s["logs_total"],s["distinct_ids"],s["locations"],s["tail"])==(4,4,3,1)
    assert [(r["event_id"],r["level"]) for r in iter_range(root,after=(60,"a"))]==[(k,"NEW") for k in "bcd"]
    with pytest.raises(ValueError,match="mismatch"):
        manifest(root,checkpoint={"fingerprint":"changed"})


def test_refuse_missing_and_repeated_ids(tmp_path):
    with pytest.raises(FileNotFoundError):
        manifest(tmp_path)
    with pytest.raises(ValueError,match="Duplicate"):
        manifest(source(tmp_path,[("x",60,"a"),("x",61,"b")]))
