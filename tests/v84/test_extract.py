from pathlib import Path

import pytest

from ops84.extract import extract_model


def test_document_only_inventory_and_traceable_relationships():
    data = extract_model([Path("knowledge/cold-start/dispatch.md")])
    assert {f["node"] for f in data["facts"] if f["kind"] == "node"} == {"portal","routing","geocoder","routes-db"}
    assert {(f["node"],f["target"]) for f in data["facts"] if f["kind"] == "edge"} == {
        ("portal","routing"), ("routing","geocoder"), ("routing","routes-db")}
    assert all(f["ref"] in data["references"] for f in data["facts"])
    assert len([f for f in data["facts"] if f["kind"] == "limit"]) == 7
    assert not data["gaps"]


def test_french_text_uncertainty_and_file_boundaries(tmp_path):
    a,b = tmp_path/"notes.txt", tmp_path/"extra.md"
    a.write_text("Service Livraison version v2.1\nLatence P95 : 1,2 s\nErreur RETARD : file lente\n"
                 "Vérifier : examiner la file\nLa latence est généralement de 50 ms.", encoding="utf8")
    b.write_text("CPU < 60%")
    model = extract_model([a,b])
    assert model["facts"][0]["version"] == "v2.1"
    assert [f["kind"] for f in model["facts"]] == ["node","limit","signature","check"]
    assert {g["reason"] for g in model["gaps"]} == {"unparsed","missing_service"}
    with pytest.raises(ValueError):
        extract_model([b])


def test_optional_openapi_and_compose_keep_secrets_out(tmp_path):
    spec = tmp_path/"api.json"
    spec.write_text('{"openapi":"3.0.3","info":{"title":"worker","version":"v2"},"paths":{"/render":{"post":{"summary":"render"}}}}')
    cfg = tmp_path/"compose.yml"
    cfg.write_text("services:\n  jobs:\n    image: local/jobs:v1\n    depends_on: [worker]\n    environment: [SECRET=private]\n")
    data = extract_model([cfg,spec])
    assert any(f.get("operation") == "POST /render" for f in data["facts"])
    assert any(f.get("target") == "worker" and f["hint"] for f in data["facts"])
    assert "private" not in str(data)
