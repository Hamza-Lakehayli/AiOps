import json
from unittest.mock import Mock

import pytest

from lab88.demo import workspace
from ops86 import investigate


@pytest.fixture
def case(tmp_path):
    return workspace(tmp_path,18791,collect=False).state.monitor.active["catalog","catalog"]


def test_choice_binds_to_real_evidence_without_text_or_identifiers(case,monkeypatch):
    def select(messages):
        data = json.loads(messages[1]["content"])
        assert all(s not in str(messages) for s in (case["id"],"catalog","455","245","confidentiel"))
        return "connected",json.dumps(dict(check=data["check"],ref=data["eligible"][0]))
    model = Mock(side_effect=select)
    monkeypatch.setattr(investigate.nvidia,"chat",model)
    investigate.answer(case,"Comment résoudre ?","off")
    model.assert_not_called()
    reply = investigate.answer(case,"Comment résoudre ? confidentiel","nvidia")
    model.assert_called_once()
    assert reply["ranking_status"]=="validated" and reply["wording_status"]=="local"
    assert reply["origins"]["steps"]=="rules" and reply["elapsed_ms"]>=0
    assert reply["anchor"] in reply["references"] and "245 ms" in reply["steps"][0]


@pytest.mark.parametrize("content,reason",[
    ({"steps":["Examiner les verrous."]},"reference"),
    ({"check":"lock","ref":"E999"},"reference"),
    ({"steps":["Examiner les verrous."]*3},"count"),
    ({"steps":"invalid"},"shape"),
    ({"steps":["Redémarrer le serveur."],"ref":"valid"},"vocabulary"),
])
def test_rejections_are_categorical_and_retain_local_facts(case,monkeypatch,content,reason):
    if content.get("ref")=="valid":
        content["ref"]=case["inquiry"]["candidates"][0]["support"][0]
    monkeypatch.setattr(investigate.nvidia,"chat",Mock(return_value=("connected",json.dumps(content))))
    r = investigate.answer(case,"Comment résoudre ?","nvidia")
    assert r["status"]=="rejected" and r["rejection"]==reason
    assert "455" in r["facts"] and r["origins"]["steps"]!="model"
    impact = investigate.answer(case,"Quel impact ?","nvidia")
    assert impact["status"]=="rejected" and "ranking_status" not in impact
