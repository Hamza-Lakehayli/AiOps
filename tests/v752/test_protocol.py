import pytest

from lab752.protocol import records,tape,study


def test_disjoint_and_deterministic():
    items=list(records())
    assert len(items)==len({r["key"] for r in items})==3200
    assert min(r["recipe"]["seed"] for r in items)>2_104_800
    assert tape(items[0])==tape(items[0])
    assert all(a[0]<b[0] for a,b in zip(tape(items[-1]).offers,tape(items[-1]).offers[1:]))
    with pytest.raises(ValueError):
        tape(dict(items[0],key="changed"))
    with pytest.raises(ValueError):
        study("../quality01")
