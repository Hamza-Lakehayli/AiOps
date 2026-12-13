import hashlib
import json

import pytest

from logml_demo.emitter import build_scenario
from logml_demo.lakehouse_source import load_export
from logml_demo.replay import iter_envelopes


def test_export_reads_only_a_complete_fingerprinted_run(tmp_path):
    scenario, logs, _ = build_scenario("healthy")
    run_id = "a" * 32
    data = "".join(json.dumps(row) + "\n" for row in iter_envelopes(logs, scenario, run_id)).encode()
    file = tmp_path / "envelopes.jsonl"
    file.write_bytes(data)
    manifest = dict(version=1, run_id=run_id, source="delta-silver", scenario=scenario,
                    sha256=hashlib.sha256(data).hexdigest())
    (tmp_path / "manifest.json").write_text(json.dumps(manifest))
    assert load_export(tmp_path) == (scenario, logs)
    file.write_bytes(data.replace(b'"INFO"', b'"ERROR"', 1))
    with pytest.raises(ValueError, match="modified"):
        load_export(tmp_path)
