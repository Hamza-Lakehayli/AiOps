import json
import sqlite3
from contextlib import closing

import pytest

from logml.early_warning_data import iter_feature_rows, iter_labelled_rows
from logml.windows import FEATURE_NAMES


def test_feature_boundaries_and_future_invariance():
    events = [(1799, "ERROR", "a", "old"), (1800, "INFO", "a", ""),
              (3299, "ERROR", "a", "older"), (3300, "WARNING", "b", "recent")]
    (_, features), = iter_feature_rows(events, [3600])
    assert features[:9] == [3, 1, 0, 1, 0, 0, 2, 1 / 3, 300]
    assert features[9:] == [1, 1, 0, 0, 0, 0]
    assert list(iter_feature_rows(events + [(3600, "FATAL", "c", "future")], [3600])) == [(3600, features)]
    assert dict(iter_feature_rows(events, [3660]))[3660][9:] == [0] * 6
    assert list(iter_feature_rows(events, [6000])) == []


def test_label_join_excludes_episode_onset_and_end_and_checks_purge(tmp_path):
    with closing(sqlite3.connect(tmp_path / "bgl.sqlite")) as db:
        db.execute("CREATE TABLE events (event_id TEXT, ts INTEGER, location TEXT, level TEXT, component TEXT, message TEXT)")
        db.execute("INSERT INTO events VALUES ('x', 3780, 'node', 'INFO', 'a', 'log')")
        db.commit()
    manifest = {"bounds": {"validation": [1800, 5400]}, "numeric_features": FEATURE_NAMES,
                "window_seconds": 1800, "step_seconds": 60, "horizon_seconds": 600,
                "cohort_percent": 100, "counts": {"validation": {"windows": 4}}}
    (tmp_path / "splits.json").write_text(json.dumps(manifest), encoding="utf-8")
    (tmp_path / "episodes.validation.jsonl").write_text('["node",3900,3960]\n', encoding="utf-8")
    decisions = tmp_path / "decisions.validation.jsonl"
    decisions.write_text("".join(json.dumps(["node", tick, [1, 0, 0, 0, 0, 0, 1, 0, tick - 3780]]) + "\n"
                                 for tick in (3840, 3900, 3960, 4020)), encoding="utf-8")
    audit = {}
    assert [(tick, onset) for _, tick, _, onset in iter_labelled_rows(tmp_path, "validation", audit=audit)] == [
        (3840, 3900), (4020, None),
    ]
    assert audit == {"keys_checked": 4, "alignment_errors": 0, "excluded_in_episode": 2}
    decisions.write_text('["node",3540,[]]\n', encoding="utf-8")
    with pytest.raises(ValueError, match="split purge"):
        list(iter_labelled_rows(tmp_path, "validation"))
