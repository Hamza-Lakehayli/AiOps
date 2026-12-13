import json
import subprocess
import sys

from logml.__main__ import _valid_evaluation, _write_evaluation_manifest


def test_run_help_exposes_archive_output_and_resume():
    result = subprocess.run(
        [sys.executable, "-m", "logml", "run", "--help"],
        check=True, capture_output=True, text=True,
    )
    assert "--archive" in result.stdout
    assert "--out" in result.stdout
    assert "--resume" in result.stdout


def test_resume_invalidates_evaluation_if_prediction_export_changes(tmp_path):
    for name, data in (
        ("frozen_model_manifest.json", '{"status":"trained"}'),
        ("report.json", '{"test_windows":1}'),
        ("report.md", "# Report\n"),
        ("predictions.csv", "variant,score\nrule,0.1\n"),
        ("splits.json", '{"target":"bgl_future_alert_episode"}'),
    ):
        (tmp_path / name).write_text(data, encoding="utf-8")
    manifest = _write_evaluation_manifest(tmp_path)
    (tmp_path / "evaluation_manifest.json").write_text(
        json.dumps(manifest), encoding="utf-8"
    )
    assert _valid_evaluation(tmp_path)
    (tmp_path / "predictions.csv").write_text("corrupted\n", encoding="utf-8")
    assert not _valid_evaluation(tmp_path)
