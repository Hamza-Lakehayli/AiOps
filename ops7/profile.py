"""Local lab provisioning. Never print or put source credentials in the checkout."""

import argparse
from dataclasses import dataclass
import hashlib
import json
import os
from pathlib import Path
import secrets
import subprocess

ROOT = Path(__file__).resolve().parents[1]
SERVICES = ("gateway", "orders", "payments", "fulfilment", "reports")
ROLES = ("owner", "viewer", "operator", "operator2", "approver", "admin")
IDENTITIES = ("customer", "gateway", "orders", "payments", "primary", "standby", "observer",
              "receipt-signing", "session", *(f"source-{s}" for s in SERVICES), *ROLES)


def digest(value):
    return hashlib.sha256(value.encode()).hexdigest()


@dataclass(frozen=True)
class Profile:
    home: Path
    private: Path
    bootstrap: str
    requested_mode: str

    def credential(self, name):
        if name not in IDENTITIES:
            raise ValueError("Unknown identity")
        path = self.private / name
        if path.is_symlink() or not path.is_file():
            raise PermissionError("Missing local credential")
        return path.read_text(encoding="ascii")

    def registry(self):
        return json.loads((self.home / "registry.json").read_bytes())


def load_profile():
    home = Path(os.environ.get("OPS7_HOME", ROOT/"artifacts/v7/state")).resolve()
    base = Path(os.environ.get("LOCALAPPDATA", Path.home()/".local/share")).resolve()
    private = base / "AiOps-V7" / digest(str(home))[:24]
    if (not home.is_relative_to(ROOT/"artifacts/v7") or home == ROOT/"artifacts/v7"
            or home.is_relative_to(ROOT/"artifacts/v7/studies") or private.resolve().is_relative_to(ROOT)):
        raise ValueError("Use an isolated V7 state directory and private local credential store")
    broker = os.environ.get("OPS7_BOOTSTRAP", "127.0.0.1:39092")
    mode = os.environ.get("OPS7_MODE", "observe")
    if broker != "127.0.0.1:39092" or mode not in ("observe", "recommend", "automatic_lab"):
        raise ValueError("Only the isolated V7 loopback profile is supported")
    return Profile(home, private, broker, mode)


def _check_permissions(directory):
    if directory.is_symlink() or not directory.is_dir():
        raise PermissionError("Unsafe credential directory")
    if os.name == "nt":
        # Python 3.13 mkdir(0700) grants the user and local administrators.
        script = """
        $ErrorActionPreference = 'Stop'
        $me = [Security.Principal.WindowsIdentity]::GetCurrent().User.Value
        $allowed = @($me, 'S-1-3-4', 'S-1-5-32-544', 'S-1-5-18')
        $items = @(Get-Item -Force -LiteralPath $env:OPS7_CHECK) + @(Get-ChildItem -Force -LiteralPath $env:OPS7_CHECK)
        foreach ($item in $items) {
            if ($item.Attributes -band [IO.FileAttributes]::ReparsePoint) { exit 1 }
            $acl = Get-Acl -LiteralPath $item.FullName
            if ($acl.GetOwner([Security.Principal.SecurityIdentifier]).Value -ne $me) { exit 1 }
            foreach ($rule in $acl.GetAccessRules($true,$true,[Security.Principal.SecurityIdentifier])) {
                if ($rule.AccessControlType -eq 'Allow' -and $rule.IdentityReference.Value -notin $allowed) { exit 1 }
            }
        }
        """
        result = subprocess.run(["powershell.exe", "-NoProfile", "-NonInteractive", "-Command", script],
                                env={**os.environ, "OPS7_CHECK": str(directory)}, timeout=15)
        if result.returncode:
            raise PermissionError("Unsafe credential ACL")
    else:
        for path in (directory, *directory.iterdir()):
            if path.is_symlink() or path.stat().st_uid != os.getuid() or path.stat().st_mode & 0o077:
                raise PermissionError("Private credentials require owner-only access")


def check(profile):
    _check_permissions(profile.private)
    registry = profile.registry()
    expected = {name: digest(profile.credential(name)) for name in IDENTITIES}
    if (registry.get("credentials") != expected or len(set(expected.values())) != len(IDENTITIES)
            or registry.get("version") != 1):
        raise ValueError("Credential registry mismatch")
    return {"identities": len(expected), "registry_id": digest(json.dumps(expected, sort_keys=True))[:16],
            "mode": "observe", "broker": profile.bootstrap}


def init(profile):
    profile.home.mkdir(parents=True, exist_ok=True)
    profile.private.mkdir(mode=0o700, parents=True, exist_ok=True)
    _check_permissions(profile.private)
    target = profile.home/"registry.json"
    if not target.exists():
        for name in IDENTITIES:
            path = profile.private/name
            if not path.exists():
                fd = os.open(path, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600)
                with os.fdopen(fd, "w", encoding="ascii") as stream:
                    stream.write(secrets.token_urlsafe(32))
        credentials = {name: digest(profile.credential(name)) for name in IDENTITIES}
        with target.open("x", encoding="utf-8") as stream:
            json.dump({"version": 1, "credentials": credentials}, stream, sort_keys=True)
    return check(profile)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("command", choices=("init", "check"))
    command = parser.parse_args().command
    print(json.dumps((init if command == "init" else check)(load_profile())))
