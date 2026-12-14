import json

import pytest

from ops84.policy import compile_policy, load, save


def test_scoped_declarative_checks_and_units(tmp_path):
    policy = compile_policy(["knowledge/cold-start/renderer.md"], "studio/test/export/render")
    rules = {(r["service"],r["metric"]):r for r in policy["checks"]}
    assert rules["exports","latency_p95"]["threshold"] == 1500
    assert rules["catalogue","cpu"]["threshold"] == .85
    assert rules["rendu","oldest_age"]["threshold"] == 90
    assert set(policy["required"]["catalogue"]) == {"db_wait_ms","db_used","cpu_ratio","duration_ms","code"}
    assert not policy["gaps"] and not policy["authority"]
    path = tmp_path/"rules.json"
    save(policy,path)
    assert load(path) == policy
    with pytest.raises(FileExistsError):
        save(policy,path)
    package = json.loads(path.read_bytes())
    package["policy"]["checks"][0]["threshold"] = 1
    path.write_text(json.dumps(package))
    with pytest.raises(ValueError):
        load(path)


def test_no_silent_threshold_or_release_selection(tmp_path):
    path = tmp_path/"service.txt"
    for body in ("Service api v1\nService api v2", "Service api v1\nP95 < 400 ms\nP95 < 500 ms"):
        path.write_text(body)
        with pytest.raises(ValueError, match="Conflicting"):
            compile_policy([path], "a/b/c/d")
    path.write_text("Service alpha\nLatency P95: 4\nPool size: 20\nAlpha calls absent.")
    policy = compile_policy([path], "a/b/c/d")
    assert [c["metric"] for c in policy["checks"]] == ["db_limit"]
    assert {"unknown_dependency", "undocumented_version", "invalid_unit_or_value", "no_runnable_checks",
            "pool_needs_occupancy_and_wait"} <= {g["reason"] for g in policy["gaps"]}


def test_threshold_equality_is_derived_from_wording():
    p = compile_policy(["knowledge/cold-start/dispatch.md"], "org/test/order/ship")
    rules = {c["service"]:c for c in p["checks"] if c["metric"]=="latency_p95"}
    assert rules["portal"]["breach"] == ">=" and rules["geocoder"]["breach"] == ">"
    assert all(set(r["refs"]) <= p["references"].keys() for r in p["checks"])
