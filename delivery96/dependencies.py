"""Install the direct console subset from the one repository dependency list."""

from pathlib import Path
import subprocess
import sys


def pins(path):
    names = {"fastapi","uvicorn","pydantic","httpx","psutil","pypdf","python-docx","PyYAML","PyJWT[crypto]"}
    lines = [line for line in path.read_text(encoding="utf8").splitlines()
             if line.partition("==")[0] in names]
    if len(lines)!=len(names) or {line.partition("==")[0] for line in lines}!=names:
        raise ValueError("Missing or duplicate console pins")
    return lines


if __name__=="__main__":
    subprocess.run([sys.executable,"-m","pip","install","--no-cache-dir","--only-binary=:all:",
                    *pins(Path(sys.argv[1]))],check=True)
