from copy import deepcopy

import pytest

from lab88.demo import workspace
from ops86.compare import compare


@pytest.fixture
def demo(tmp_path):
    return workspace(tmp_path,18791,collect=False)


def selected(demo):
    active = demo.state.monitor.active
    return [active["catalog","storefront"],active["catalog","catalog"],
            active["processing","facturation"],active["processing","livraison"]]


def test_verified_link_and_independent_objections(demo):
    cases = selected(demo)
    cases[0]["conversation"] = [dict(topic="next",subject="private",check="lock")]
    before = deepcopy(cases)
    r = compare(cases,"Ces incidents sont-ils liés ?")
    edge, = r["links"]
    assert (edge["parent"],edge["child"])==("A","B")
    assert "455 ms sur 520 ms" in r["synthesis"] and "245 ms" in r["cases"][1]["facts"]
    assert "transaction bloquante" in str(r["unknowns"]) and len(r["differences"])==2
    assert r["cases"][3]["verdict"]=="ambiguous" and not r["authority"]
    assert "private" not in str(r) and cases==before
    cases[0]["inquiry"]["entries"][edge["ref"]]["source"][0]="different"
    assert not compare(cases,"En commun ?")["links"]


def test_scoped_aliases_and_priority(demo):
    cases = selected(demo)[:2]
    r = compare(cases,"A:E1 B:E1")
    assert [c["references"][0]["id"] for c in r["cases"]]==[c["id"] for c in cases]
    assert compare(cases,"E1 ?")["topic"]=="alias"
    assert compare(cases,"Redémarre tout")["topic"]=="action"
    cases[0]["resolved"]=cases[0]["opened"]+1
    assert compare(cases,"Lequel en premier ?")["priority"]=="B"
    cases[1]["app"]="different"
    assert not compare(cases,"Sont-ils liés ?")["links"]
