"""Cold workspace copies. Only restore into a new, empty slot."""

import argparse
from contextlib import closing,contextmanager
from hashlib import file_digest
import json
from pathlib import Path
import re
import shutil
import sqlite3
from tempfile import TemporaryDirectory


@contextmanager
def owner(root):
    # Linux container only. The console and maintenance jobs share this lock.
    import fcntl
    with (root/".owner").open("a") as handle:
        try:
            fcntl.flock(handle,fcntl.LOCK_EX|fcntl.LOCK_NB)
        except BlockingIOError:
            raise RuntimeError("Arrêtez la console avant la maintenance.") from None
        yield


def inventory(root):
    if root.is_symlink() or not root.is_dir():
        raise ValueError("Invalid workspace")
    files = {}
    for path in root.rglob("*"):
        if path.is_symlink() or not (path.is_file() or path.is_dir()):
            raise ValueError("Unexpected link or special file")
        if path.is_dir():
            continue
        if path.name.endswith(("-journal","-wal","-shm")):
            raise ValueError("Unclean database shutdown")
        if path.suffix==".sqlite":
            with closing(sqlite3.connect(path.resolve().as_uri()+"?mode=ro",uri=True)) as db:
                if db.execute("PRAGMA integrity_check").fetchall()!=[("ok",)]:
                    raise ValueError("Database integrity check failed")
                if path.name=="workspace.sqlite":
                    db.execute("SELECT key,config FROM apps LIMIT 0")
                    db.execute("SELECT id,body FROM cases LIMIT 0")
        with path.open("rb") as stream:
            files[path.relative_to(root).as_posix()] = file_digest(stream,"sha256").hexdigest()
    if "workspace.sqlite" not in files:
        raise ValueError("Missing workspace")
    return files


def transfer(root,backups,command,name):
    if not re.fullmatch("[a-z0-9][a-z0-9_-]{0,47}",name):
        raise ValueError("Invalid backup name")
    live = root/"live"
    archive = backups/name
    if archive.is_symlink():
        raise ValueError("Invalid archive")
    if command=="backup":
        source,destination = live,archive
        manifest = inventory(live)
    elif command=="restore":
        source,destination = archive/"live",live
        manifest = json.loads((archive/"manifest.json").read_bytes())
        if inventory(source)!=manifest:
            raise ValueError("Backup mismatch")
    else:
        raise ValueError("Invalid command")
    if destination.exists() or destination.is_symlink():
        raise FileExistsError("Refusing to overwrite an existing slot")
    with TemporaryDirectory(dir=destination.parent) as tmp:
        stage = Path(tmp)/"snapshot"
        copy = stage/"live"
        shutil.copytree(source,copy,symlinks=True)
        if inventory(copy)!=manifest or inventory(source)!=manifest:
            raise ValueError("Workspace changed")
        if command=="backup":
            (stage/"manifest.json").write_text(json.dumps(manifest,sort_keys=True),encoding="utf8")
            stage.rename(destination)
        else:
            copy.rename(destination)
    return len(manifest)


if __name__=="__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("command",choices=("backup","restore"))
    parser.add_argument("name")
    args = parser.parse_args()
    root = Path("/srv/artifacts")
    with owner(root):
        print(transfer(root,Path("/backup"),args.command,args.name),"fichiers vérifiés")
