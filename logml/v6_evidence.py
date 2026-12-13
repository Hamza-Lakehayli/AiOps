"""Immutable, content-addressed local study outputs."""

import hashlib
import json
from pathlib import Path
from tempfile import TemporaryDirectory


def digest(path):
    with Path(path).open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def fingerprint(value):
    return hashlib.sha256(json.dumps(value, sort_keys=True, allow_nan=False).encode()).hexdigest()


def read(path):
    return json.loads(Path(path).read_bytes())


def write(path, value):
    Path(path).write_text(json.dumps(value, ensure_ascii=False, sort_keys=True, allow_nan=False, indent=2) + "\n",
                          encoding="utf-8", newline="\n")


def sources(*names):
    return {name: digest(Path(__file__).with_name(name + ".py")) for name in ("v6_evidence", *names)}


def verify(root, expected=None):
    root = Path(root)
    seal = read(root / "seal.json")
    if expected is not None and fingerprint(seal["inputs"]) != fingerprint(expected):
        raise ValueError(f"Inputs changed; use a new output directory: {root}")
    actual = {p.relative_to(root).as_posix(): digest(p) for p in root.rglob("*")
              if p.is_file() and p != root / "seal.json"}
    if actual != seal["files"] or seal["digest"] != fingerprint([seal["inputs"], actual]):
        raise ValueError(f"Invalid evidence seal: {root}")
    return seal["digest"]


def publish(out, inputs, build, name="report.json"):
    out = Path(out)
    if not out.exists():
        out.parent.mkdir(parents=True, exist_ok=True)
        with TemporaryDirectory(prefix=f".{out.name}-", dir=out.parent) as temp:
            stage = Path(temp) / "result"
            stage.mkdir()
            report = build(stage)
            write(stage / name, report)
            files = {p.relative_to(stage).as_posix(): digest(p) for p in stage.rglob("*") if p.is_file()}
            write(stage / "seal.json", dict(inputs=inputs, files=files, digest=fingerprint([inputs, files])))
            if out.exists():
                raise FileExistsError(out)
            stage.rename(out)
    verify(out, inputs)
    return read(out / name)
