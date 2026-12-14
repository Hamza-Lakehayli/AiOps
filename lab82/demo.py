"""Demonstrate diagnosis on a synthetic incident without changing any shop state."""

import argparse
import json
from pathlib import Path
from tempfile import TemporaryDirectory

from ops82.investigate import diagnose
from . import scenarios


def demo(fault, provider):
    with TemporaryDirectory() as tmp:
        home = Path(tmp)
        scenarios.prepare(home)
        case, probes = scenarios.sample(fault, 82, home)
        return dict(source="synthetic_demo", **diagnose(case, probes, provider))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--scenario", choices=list(scenarios.TARGETS), default="pool")
    parser.add_argument("--advisor", choices=["nvidia", "local", "off"], default="nvidia")
    parser.add_argument("--markdown", action="store_true")
    args = parser.parse_args()
    result = demo(args.scenario, args.advisor)
    if args.markdown:
        from ops82.report import render
        print(render(result))
    else:
        print(json.dumps(result, indent=2, ensure_ascii=False, allow_nan=False))
