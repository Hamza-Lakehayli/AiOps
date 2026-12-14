"""An isolated virtual-clock demonstration. Never writes to an operator workspace."""

import json
from pathlib import Path
from tempfile import TemporaryDirectory

from .workloads import Trial


def demo():
    with TemporaryDirectory() as tmp:
        trial = Trial(Path(tmp), "dispatch", 85)
        cold = trial.healthy(110)
        for i in range(7):
            trial.healthy(110+i)
        before = trial.confirm(0)
        trial.confirm(1)
        trial.confirm(2)
        later, alert = trial.window(450)
        novel, _ = trial.window(115, pattern="retry")
        trial.engine.journal.rollback(11)
        after, _ = trial.window(450)
        return dict(source="isolated_virtual_clock", initial_support=cold["comparison"]["support"],
                    before_feedback=before["shadow"], documented_warning=alert is not None,
                    observed_p95_ms=later["window"]["values"]["duration_ms"],
                    learned=later["comparison"], after_feedback=later["shadow"],
                    new_patterns=novel["comparison"]["novelty"], after_rollback=after["shadow"], authority=False)


if __name__ == "__main__":
    print(json.dumps(demo(), indent=2))
