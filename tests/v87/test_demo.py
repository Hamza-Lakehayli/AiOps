from fastapi.testclient import TestClient

from lab87.demo import workspace


def test_disclosed_example_has_two_corroborated_traces_and_one_undeclared_hop(tmp_path):
    app = workspace(tmp_path, 8791)
    with TestClient(app, base_url="http://127.0.0.1:8791", headers={"X-AiOps":"live"}) as client:
        graph = client.get("/api/apps/catalog").json()["topology"]
        assert {(x["source"],x["target"],x["count"],x["status"]) for x in graph["links"]} == {
            ("storefront","catalog",2,"corroborated"), ("catalog","inventory",2,"observed_only")}
        cases = client.get("/api/live").json()["incidents"]
        item, = [c for c in cases if c["service"] == "catalog"]
        assert "synthétique" in item["name"] and not item["authority"]
        detail = client.get("/api/incidents/"+item["id"]).json()
        assert detail["evidence"]["database"]["mechanism"] == "relation_lock"
        assert not client.get("/api/apps/catalog/learning").json()["counts"].get("healthy")
