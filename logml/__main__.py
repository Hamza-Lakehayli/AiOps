"""Commands for the local BGL prediction pilot."""

import argparse
import hashlib
import json
import sqlite3
from pathlib import Path

from .bgl import SHA256, write_json

SPLITS = ("train", "validation", "test")
WINDOW_KINDS = ("decisions", "targets", "episodes")
DOWNSTREAM_NAMES = (
    *(f"{kind}.{split}.jsonl" for kind in WINDOW_KINDS for split in SPLITS),
    "splits.json", "windows_manifest.json",
    *(f"embeddings.{split}.f32.npy" for split in SPLITS),
    "embedding_manifest.json", "forest-structured.pkl", "forest-hybrid.pkl",
    "frozen_model_manifest.json", "scores.validation.jsonl", "training-sample.jsonl",
    "predictions.csv", "report.json", "report.md", "evaluation_manifest.json",
)


def _sha256(path):
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for block in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def _line_count(path):
    with path.open("rb") as stream:
        return sum(block.count(b"\n") for block in iter(lambda: stream.read(1024 * 1024), b""))


def _remove(out, names):
    for name in names:
        path = out / name
        if path.exists() and path.is_file():
            path.unlink()


def _valid_profile(out, archive):
    manifest_path, profile_path, database = out / "manifest.json", out / "profile.json", out / "bgl.sqlite"
    if not all(path.is_file() for path in (manifest_path, profile_path, database)):
        return False
    try:
        manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
        profile = json.loads(profile_path.read_text(encoding="utf-8"))
        if manifest.get("archive_sha256") != SHA256 or _sha256(archive) != SHA256:
            return False
        if profile.get("lines") != 4_747_963 or profile.get("alerts") != 348_460:
            return False
        with sqlite3.connect(database) as db:
            return (
                db.execute("SELECT COUNT(*) FROM events").fetchone()[0] == profile["lines"]
                and db.execute("SELECT COUNT(*) FROM labels").fetchone()[0] == profile["alerts"]
            )
    except (OSError, ValueError, KeyError, sqlite3.Error):
        return False


def _windows_manifest(out):
    splits_path = out / "splits.json"
    splits = json.loads(splits_path.read_text(encoding="utf-8"))
    if splits.get("target") != "bgl_future_alert_episode" or splits.get("cohort_percent") not in (5, 20):
        return None
    files = {}
    for split in SPLITS:
        expected = splits["counts"][split]["windows"]
        for kind in WINDOW_KINDS:
            path = out / f"{kind}.{split}.jsonl"
            count = _line_count(path)
            expected_count = expected if kind != "episodes" else splits["counts"][split]["episodes"]
            if count != expected_count:
                return None
            files[path.name] = _sha256(path)
    profile_sha = _sha256(out / "profile.json")
    return {
        "profile_sha256": profile_sha,
        "splits_sha256": _sha256(splits_path),
        "files": files,
    }


def _valid_windows(out):
    try:
        computed = _windows_manifest(out)
        if computed is None:
            return False
        record = out / "windows_manifest.json"
        if record.exists():
            return json.loads(record.read_text(encoding="utf-8")) == computed
        # Existing complete windows from the earlier prototype get sealed once.
        write_json(record, computed)
        return True
    except (OSError, ValueError, KeyError, TypeError):
        return False


def _valid_embeddings(out):
    try:
        import numpy as np

        manifest = json.loads((out / "embedding_manifest.json").read_text(encoding="utf-8"))
        if (
            manifest.get("model") != "sentence-transformers/all-MiniLM-L6-v2"
            or manifest.get("revision") != "1110a243fdf4706b3f48f1d95db1a4f5529b4d41"
            or manifest.get("dimensions") != 384
        ):
            return False
        counts = json.loads((out / "splits.json").read_text(encoding="utf-8"))["counts"]
        for split in SPLITS:
            item = manifest["splits"][split]
            decision_path = out / f"decisions.{split}.jsonl"
            if item["decision_sha256"] != _sha256(decision_path):
                return False
            matrix = np.load(out / f"embeddings.{split}.f32.npy", mmap_mode="r")
            if matrix.shape != (counts[split]["windows"], 384):
                return False
            if item["windows"] != counts[split]["windows"]:
                return False
            del matrix
        return True
    except (OSError, ValueError, KeyError, TypeError):
        return False


def _valid_training(out):
    try:
        manifest = json.loads((out / "frozen_model_manifest.json").read_text(encoding="utf-8"))
        if manifest.get("status") != "trained":
            return False
        for info in manifest["models"].values():
            if _sha256(out / info["file"]) != info["sha256"]:
                return False
        sample = out / "training-sample.jsonl"
        scores = out / "scores.validation.jsonl"
        if _sha256(sample) != manifest["training"]["sample_keys_sha256"]:
            return False
        if _sha256(scores) != manifest["validation_scores_sha256"]:
            return False
        count = json.loads((out / "splits.json").read_text(encoding="utf-8"))["counts"]["validation"]["windows"]
        return _line_count(scores) == count and set(manifest["validation_thresholds"]) == {
            "rule", "structured", "hybrid"
        }
    except (OSError, ValueError, KeyError, TypeError):
        return False


def _write_evaluation_manifest(out):
    return {
        "frozen_model_manifest_sha256": _sha256(out / "frozen_model_manifest.json"),
        "report_sha256": _sha256(out / "report.json"),
        "markdown_sha256": _sha256(out / "report.md"),
        "predictions_sha256": _sha256(out / "predictions.csv"),
        "splits_sha256": _sha256(out / "splits.json"),
    }


def _valid_evaluation(out):
    try:
        saved = json.loads((out / "evaluation_manifest.json").read_text(encoding="utf-8"))
        return saved == _write_evaluation_manifest(out)
    except (OSError, ValueError, KeyError, TypeError):
        return False


def run_pipeline(archive, out, resume):
    from .bgl import profile_archive
    from .embeddings import embed_windows
    from .evaluate import evaluate_test
    from .models import train_models
    from .windows import build_windows

    out.mkdir(parents=True, exist_ok=True)
    if not archive.is_file():
        raise ValueError(f"Dataset archive not found: {archive}")
    if resume and _valid_profile(out, archive):
        print("profile: reused", flush=True)
    else:
        _remove(out, DOWNSTREAM_NAMES + ("bgl.sqlite", "bgl.sqlite.tmp", "profile.json", "manifest.json"))
        print("profile: building", flush=True)
        profile_archive(archive, out)

    if resume and _valid_windows(out):
        print("windows: reused", flush=True)
    else:
        _remove(out, DOWNSTREAM_NAMES)
        print("windows: building", flush=True)
        build_windows(out)
        computed = _windows_manifest(out)
        if computed is None:
            raise ValueError("Generated window files failed their count checks.")
        write_json(out / "windows_manifest.json", computed)

    if resume and _valid_embeddings(out):
        print("embeddings: reused", flush=True)
    else:
        _remove(out, (
            *(f"embeddings.{split}.f32.npy" for split in SPLITS),
            "embedding_manifest.json", "forest-structured.pkl", "forest-hybrid.pkl",
            "frozen_model_manifest.json", "scores.validation.jsonl", "training-sample.jsonl",
            "predictions.csv", "report.json", "report.md", "evaluation_manifest.json",
        ))
        print("embeddings: computing with pinned Hugging Face snapshot", flush=True)
        embed_windows(out)
        if not _valid_embeddings(out):
            raise ValueError("Generated embedding files failed manifest/shape checks.")

    if resume and _valid_training(out):
        print("training: reused frozen models and validation thresholds", flush=True)
    else:
        _remove(out, (
            "forest-structured.pkl", "forest-hybrid.pkl", "frozen_model_manifest.json",
            "scores.validation.jsonl", "training-sample.jsonl",
            "predictions.csv", "report.json", "report.md", "evaluation_manifest.json",
        ))
        print("training: fitting two forests; selecting thresholds on validation", flush=True)
        train_models(out)
        if not _valid_training(out):
            raise ValueError("Trained model artifacts failed manifest checks.")

    if resume and _valid_evaluation(out):
        print("evaluation: reused held-out test report", flush=True)
    else:
        _remove(out, ("predictions.csv", "report.json", "report.md", "evaluation_manifest.json"))
        print("evaluation: scoring the frozen test split", flush=True)
        evaluate_test(out, "test")
        write_json(out / "evaluation_manifest.json", _write_evaluation_manifest(out))
        if not _valid_evaluation(out):
            raise ValueError("Evaluation report failed manifest checks.")
    print(f"V1 complete: {(out / 'report.md').resolve()} ; {(out / 'predictions.csv').resolve()}", flush=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    profile = commands.add_parser("profile", help="Verify and parse the Loghub BGL ZIP")
    profile.add_argument("--archive", type=Path, default=Path("BGL.zip"))
    profile.add_argument("--out", type=Path, default=Path("artifacts/logml"))
    windows = commands.add_parser("windows", help="Build chronological decision windows")
    windows.add_argument("--out", type=Path, default=Path("artifacts/logml"))
    commands.add_parser("encode-smoke", help="Check the actual pinned Hugging Face encoder")
    embed = commands.add_parser("embed", help="Encode and aggregate log messages")
    embed.add_argument("--out", type=Path, default=Path("artifacts/logml"))
    embed.add_argument("--batch-size", type=int, default=32)
    train = commands.add_parser("train", help="Fit the rule and both forest variants")
    train.add_argument("--out", type=Path, default=Path("artifacts/logml"))
    evaluate = commands.add_parser("evaluate", help="Evaluate frozen models on held-out test")
    evaluate.add_argument("--out", type=Path, default=Path("artifacts/logml"))
    evaluate.add_argument("--split", choices=("test",), default="test")
    run = commands.add_parser("run", help="Run or resume the full local BGL prototype")
    run.add_argument("--archive", type=Path, default=Path("BGL.zip"))
    run.add_argument("--out", type=Path, default=Path("artifacts/logml"))
    run.add_argument("--resume", action="store_true")
    args = parser.parse_args()
    try:
        if args.command == "profile":
            from .bgl import profile_archive

            stats = profile_archive(args.archive, args.out)
            print(json.dumps({k: stats[k] for k in ("lines", "alerts", "empty_messages", "rejected")}))
        elif args.command == "windows":
            from .windows import build_windows

            print(json.dumps(build_windows(args.out), indent=2))
        elif args.command == "encode-smoke":
            from .embeddings import smoke

            print(json.dumps(smoke()))
        elif args.command == "embed":
            from .embeddings import embed_windows

            print(json.dumps(embed_windows(args.out, args.batch_size), indent=2))
        elif args.command == "train":
            from .models import train_models

            print(json.dumps(train_models(args.out), indent=2))
        elif args.command == "evaluate":
            from .evaluate import evaluate_test

            print(json.dumps(evaluate_test(args.out, args.split), indent=2))
        elif args.command == "run":
            run_pipeline(args.archive, args.out, args.resume)
    except (OSError, ValueError) as exc:
        parser.exit(1, f"Error: {exc}\n")


if __name__ == "__main__":
    main()
