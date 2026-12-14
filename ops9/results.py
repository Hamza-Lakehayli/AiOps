"""Read-only display of the published lab report, never an authorization source."""

import json
from pathlib import Path

REPORT = Path(__file__).resolve().parents[1]/"docs/evidence/v9-reserve01.json"


def summary(path=REPORT):
    try:
        data = json.loads(path.read_bytes())
        if data["authority"] is not False or data["synthetic"] is not True:
            return None
        audit = json.loads(path.with_name("v9-audit.json").read_bytes())
        if audit["authority"] is not False:
            return None
        groups = {}
        for name,regime in data["regimes"].items():
            challenger = regime["arms"]["challenger"]
            costs = audit["regimes"][name]
            groups[name] = dict(pairs=regime["pairs"],positive=regime["positive"],gain=regime["gain"],
                failures=regime["failures"],net_95=regime["net_95"],episodes=regime["arms"]["passive"]["episodes"],
                prevented=challenger["prevented"],extra=challenger["extra"],cost=challenger["cost"],
                controls=costs["controls"],control_starts=costs["starts_without_passive_episode"],
                feedback_late=regime["arms"]["feedback"]["late"],
                passive_late=regime["arms"]["passive"]["late"],late=challenger["late"])
        model = {}
        for band in ("moderate","growing","severe"):
            sample = data["model"].get(band,{})
            pairs = sample.get("pairs",0)
            model[band] = dict(pairs=pairs,choice=sample["choice"] if pairs>=8 else "passive")
        return dict(regimes=groups,model=model,decision=data["decision"],authority=False)
    except (OSError,ValueError,KeyError,TypeError,AttributeError):
        return None
