from contextlib import closing
from io import BytesIO
import json
from pathlib import Path
import sqlite3

from docx import Document
import pytest

from ops811 import library, sources

SHOP = Path(__file__).resolve().parents[2]/"knowledge/shop/application.json"
KEY = "pilot/lab/checkout/shop"


def test_snapshot_is_independent_of_source_and_time_bounded(tmp_path, monkeypatch):
    clock = [100.]
    monkeypatch.setattr(library.time, "time", lambda:clock[0])
    manifest = json.loads(SHOP.read_bytes())
    manifest["sources"] = [{"file":"guide.md", "nodes":["payments"]}]
    path = tmp_path/"app.json"
    path.write_text(json.dumps(manifest))
    guide = tmp_path/"guide.md"
    guide.write_text("# Checkout\nCheck acquisition latency.")
    ref = library.stage(tmp_path, path)
    assert library.stage(tmp_path, path) == ref
    assert library.read(tmp_path, KEY, 101) is None
    clock[0] = 200.
    library.review(tmp_path, ref, "approve")
    assert library.read(tmp_path, "other/lab/checkout/shop", 201) is None
    assert library.read(tmp_path, KEY, 199) is None
    guide.write_text("Other text")
    original = library.read(tmp_path, KEY, 201)
    hit = library.search(original, "ACQUISITION latency", ["payments"])["hits"][0]
    assert library.resolve(original, hit["citation"])["text"] == "Check acquisition latency."
    assert not library.search(original, "acquisition", ["orders"])["hits"]
    with pytest.raises(sqlite3.IntegrityError):
        library.stage(tmp_path, path)
    manifest["revision"] = 2
    path.write_text(json.dumps(manifest))
    clock[0] = 300.
    updated = library.stage(tmp_path, path)
    library.review(tmp_path, updated, "approve")
    with pytest.raises(ValueError):
        library.resolve(library.read(tmp_path, KEY, 301), hit["citation"])
    clock[0] = 400.
    library.review(tmp_path, updated, "withdraw")
    assert library.read(tmp_path, KEY, 401) is None
    assert library.read(tmp_path, KEY, 390)["withdrawn"] is None
    assert library.read(tmp_path, KEY, 250) == original


def test_tampered_content_is_not_searchable(tmp_path):
    ref = library.stage(tmp_path, SHOP)
    library.review(tmp_path, ref, "approve")
    with closing(sqlite3.connect(library.store(tmp_path))) as db, db:
        db.execute("UPDATE packages SET body='{}'")
    with pytest.raises(ValueError):
        library.read(tmp_path, KEY, 2_000_000_000)


def test_local_sources_and_openapi_without_external_resolution(tmp_path):
    app = tmp_path/"app"
    app.mkdir()
    (tmp_path/"outside.md").write_text("forbidden")
    (app/"empty.txt").write_text("   ")
    for filename in ("../outside.md", "empty.txt", "missing.doc"):
        with pytest.raises((ValueError, OSError)):
            sources.ingest(app, [dict(file=filename, nodes=["orders"])], {"orders"})
    api = dict(openapi="3.0.3", paths={"/status":{"get":dict(summary="Check job",
               responses={"200":{"description":"OK"}, "400":{"$ref":"https://invalid.example/path"}})}})
    (location, text), = sources.extract(".json", json.dumps(api).encode())
    assert location == "GET /status" and "200: OK" in text and "invalid.example" not in text
    with pytest.raises(ValueError):
        list(sources.extract(".yaml", b"unrelated: true"))


def test_docx_blocks_and_passage_limits():
    document = Document()
    document.add_paragraph("Queue contention")
    document.add_table(rows=1, cols=2).cell(0, 0).text = "Worker"
    data = BytesIO()
    document.save(data)
    items = list(sources.extract(".docx", data.getvalue()))
    assert items[0] == ("block 1", "Queue contention")
    assert items[1][0] == "block 2, row 1" and "Worker" in items[1][1]
    text = "signal "*2000
    parts = list(sources.chunks(text))
    assert max(map(len, parts)) <= sources.MAX_TEXT and " ".join(parts) == text.strip()


def test_second_app_has_separate_versions_sources_and_citations(tmp_path):
    (tmp_path/"renderer.md").write_text("# CSV export\nCheck renderer backlog before retrying exports.")
    renderer = dict(scope="studio/test", journey="export", application="renderer", revision=1,
                    nodes={"producer":dict(kind="service", version="v3"),
                           "exports":dict(kind="queue", version="v2"),
                           "renderer":dict(kind="worker", version="v4")},
                    edges=[["producer","produces","exports"], ["renderer","consumes","exports"]],
                    sources=[dict(file="renderer.md", nodes=["renderer"])])
    manifest = tmp_path/"another.json"
    manifest.write_text(json.dumps(renderer))
    for path in (SHOP, manifest):
        library.review(tmp_path, library.stage(tmp_path, path), "approve")
    package = library.read(tmp_path, "studio/test/export/renderer", library.time.time())
    assert library.compatible(package, {"producer":"v3", "renderer":"v4"})
    item, = library.search(package, "backlog", ["renderer"])["hits"]
    shop = library.read(tmp_path, KEY, library.time.time())
    with pytest.raises(ValueError):
        library.resolve(shop, item["citation"])
