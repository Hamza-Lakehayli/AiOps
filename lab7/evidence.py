"""Write-once study components with upstream provenance and exact file inventories."""

import hashlib
import json
from pathlib import Path
from tempfile import TemporaryDirectory

from ops7.profile import ROOT


def digest(path):
    with path.open("rb") as stream:
        return hashlib.file_digest(stream,"sha256").hexdigest()


def code(*names):
    return {n:digest(ROOT/(n.replace(".","/")+".py")) for n in ("lab7.evidence",*names)}


def read(path):
    return json.loads(path.read_bytes())


def write(path,data):
    path.write_text(json.dumps(data,sort_keys=True,allow_nan=False,indent=2)+"\n",encoding="utf-8",newline="\n")


def fingerprint(data):
    return hashlib.sha256(json.dumps(data,sort_keys=True,allow_nan=False).encode()).hexdigest()


def inventory(folder):
    result = {}
    for path in folder.rglob("*"):
        if path.is_symlink():
            raise ValueError("Unexpected link in evidence")
        if path.is_file() and path!=folder/"seal.json":
            result[path.relative_to(folder).as_posix()] = digest(path)
    return result


def verify(folder,inputs=None):
    seal = read(folder/"seal.json")
    if inputs is not None and fingerprint(inputs)!=fingerprint(seal["inputs"]):
        raise ValueError(f"Changed provenance for {folder.name}; use a new study ID")
    files = inventory(folder)
    if files!=seal["files"] or fingerprint([seal["inputs"],files])!=seal["digest"]:
        raise ValueError(f"Invalid evidence in {folder.name}")
    return seal["digest"]


def publish(folder,inputs,build):
    if not folder.exists():
        folder.parent.mkdir(parents=True,exist_ok=True)
        with TemporaryDirectory(dir=folder.parent,prefix=".stage-") as tmp:
            stage = Path(tmp)/"result"
            stage.mkdir()
            write(stage/"report.json",build(stage))
            files = inventory(stage)
            write(stage/"seal.json",dict(inputs=inputs,files=files,digest=fingerprint([inputs,files])))
            if folder.exists():
                raise FileExistsError(folder)
            stage.rename(folder)
    verify(folder,inputs)
    return read(folder/"report.json")
