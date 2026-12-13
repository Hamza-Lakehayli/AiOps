from collections import Counter

import pytest

from lab751.protocol import CHALLENGE,records,tape
from lab7.workloads import PROFILES


def test_holdout_inventory_and_reconstruction():
    items=list(records())
    assert len(items)==len({r["key"] for r in items})==4800
    assert not set(CHALLENGE).intersection(PROFILES)
    assert set(Counter((r["recipe"]["split"],r["recipe"]["profile"]) for r in items).values())=={160}
    assert all(r["recipe"]["seed"]>=2100000 for r in items)
    assert tape(items[-1])==tape(items[-1])
    with pytest.raises(ValueError):
        tape(dict(items[0],key="tampered"))
