from copy import deepcopy

from lab7.replay import simulate
from lab9 import study


def test_independent_populations_identical_arms_before_action_and_failed_capacity():
    train = list(study.records(True))
    test = list(study.records(False))
    assert not {r["seed"] for r in train}.intersection(r["seed"] for r in test)
    profile = next(r for r in train if r["profile"]=="surge" and r["split"]=="shock" and r["variant"]=="base")
    tape = study.make_tape(dict(profile,reserve_available=False))
    base = simulate(tape)
    score = study.score(tape,base,base,None)
    point,arms = study.paired(tape,base,score,set())
    assert point and arms["fixed"]["reason"]=="unavailable" and arms["fixed"]["cost"]==300
    assert all((r["late"],r["episodes"],r["completed"])==(score["late"],score["episodes"],len(base.keys))
               for r in arms.values())
    first,_ = study.observe(base,set())
    altered = deepcopy(base)
    altered.finishes = [end+1000 if end>first[0] else end for end in base.finishes]
    assert study.observe(altered,set())[0]==first
    assert study.observe(base,set(range(0,study.END,5)))==(None,None)


def test_training_penalizes_additional_episodes_and_excludes_duplicate_impaired_tapes():
    actions = {k:dict(extra=0,late=100,cost=0,setup=0) for k in study.ARMS}
    actions["feedback"] = dict(extra=1,late=0,cost=100,setup=30)
    actions["fixed"] = dict(extra=0,late=12,cost=300,setup=30)
    rows = [dict(regime=k,band="growing",arms=actions) for k in ("shock","shock_impaired") for _ in range(9)]
    item = study.fit(rows)["growing"]
    assert item["pairs"]==9 and item["choice"]=="fixed"
