import json
from unittest.mock import Mock

import httpx
import pytest

from ops8 import advisor, nvidia


@pytest.fixture
def case():
    return dict(incident="private-incident", finding="queue_pressure",
                evidence=[dict(id="persistent-id", code="net_jobs", value=123456)],
                hypotheses=[dict(code="queue_pressure", status="supported", missing=[],
                                 contradictions=[], support=["persistent-id"])])


def test_fallback_only_for_slow_local_and_only_ephemeral_labels(monkeypatch, case):
    cloud = Mock(return_value=("connected", '{"reference":"E1"}'))
    monkeypatch.setattr(nvidia, "chat", cloud)
    monkeypatch.setattr(advisor, "local", lambda messages:'{"reference":"E1"}')
    assert advisor.advise(case, "auto")["provider"] == "ollama"
    monkeypatch.setattr(advisor, "local", Mock(side_effect=httpx.ReadTimeout("slow")))
    assert advisor.advise(case, "local")["status"] == "timeout"
    cloud.assert_not_called()
    result = advisor.advise(case, "auto")
    assert result["reference"] == "persistent-id" and not result["authority"]
    payload = json.dumps(cloud.call_args.args)
    assert all(s not in payload for s in ("private-incident", "persistent-id", "123456"))
    cloud.return_value = "connected", '{"reference":"E2"}'
    assert advisor.advise(case, "auto")["status"] == "invalid_response"


def test_invalid_or_unsupported_response_never_triggers_nvidia(monkeypatch, case):
    cloud = Mock()
    monkeypatch.setattr(nvidia, "chat", cloud)
    monkeypatch.setattr(advisor, "local", lambda messages:'{"reference":"E1","action":"run"}')
    assert advisor.advise(case, "auto")["status"] == "invalid_response"
    case["hypotheses"][0]["contradictions"].append("contrary")
    assert advisor.advise(case, "auto")["status"] == "abstained"
    cloud.assert_not_called()


def test_missing_key_and_provider_error_do_not_disclose_secrets(monkeypatch, tmp_path):
    monkeypatch.setattr(nvidia, "ENV_FILE", tmp_path / ".env")
    monkeypatch.delenv("NVIDIA_API_KEY", raising=False)
    assert nvidia.status(True) == "missing_key"
    monkeypatch.setenv("NVIDIA_API_KEY", "test-secret")
    monkeypatch.setattr(httpx.Client, "post", Mock(side_effect=httpx.ConnectError("test-secret")))
    assert nvidia.status() == "configured"
    assert nvidia.status(True) == "unavailable"


def test_project_key_is_local_and_process_key_takes_priority(monkeypatch, tmp_path):
    env = tmp_path / ".env"
    monkeypatch.setattr(nvidia, "ENV_FILE", env)
    monkeypatch.delenv("NVIDIA_API_KEY", raising=False)
    env.write_text('# NVIDIA_API_KEY=ignored\nNVIDIA_API_KEY="project-test"\n', encoding="utf-8-sig")
    post = Mock(return_value=Mock(status_code=401))
    monkeypatch.setattr(httpx.Client, "post", post)
    assert nvidia.status() == "configured"
    post.assert_not_called()
    assert nvidia.status(True) == "unauthorized"
    assert post.call_args.kwargs["headers"]["Authorization"] == "Bearer project-test"
    env.write_text("NVIDIA_API_KEY=\n", encoding="utf-8")
    assert nvidia.status() == "missing_key"
    env.write_text("NVIDIA_API_KEY=project-test\n", encoding="utf-8")
    monkeypatch.setenv("NVIDIA_API_KEY", "process-test")
    assert nvidia.status(True) == "unauthorized"
    assert post.call_args.kwargs["headers"]["Authorization"] == "Bearer process-test"
