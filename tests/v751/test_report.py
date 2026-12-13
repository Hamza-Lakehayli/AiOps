import pytest

from lab751.report import check_rows,release
from ops7.rules import FAMILIES


def test_reconciliation_does_not_accept_relabelled_denominators():
    item=dict(counts={"useful":1,"late":1},total=2,seconds=[300],exposure=43200,opportunities=1)
    stats=dict(counts=item["counts"],episodes=2,useful=1,emissions=2,days=.5,missed=1,
               precision=.5,recall=.5,burden=2.)
    check_rows([item],stats)
    for change in ({"precision":1},{"days":1},{"missed":0},{"recall":1}):
        with pytest.raises(ValueError):
            check_rows([item],stats|change)
    with pytest.raises(ValueError):
        check_rows([item|{"seconds":[299]}],stats)


def test_one_fast_episode_is_not_proof_of_live_qualification():
    offline={"decision":{"reasons":[]}}
    timing=dict(integrity=True,starts=0,missing=0,unexpected=0,
                families={f:dict(total=1,exposure=2160,p95_s=.5) for f in FAMILIES})
    result=release(offline,timing)
    assert result["decision"]=="hold" and len(result["reasons"])==3 and not result["authority"]
