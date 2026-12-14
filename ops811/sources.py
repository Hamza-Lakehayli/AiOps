"""Bounded local extraction. Never dereference links or OpenAPI references."""

from hashlib import sha256
from io import BytesIO
import json
from pathlib import Path
import re
from zipfile import ZipFile

from ops81.memory import digest

MAX_FILE = 8 * 1024 * 1024
MAX_PASSAGES = 1200
MAX_TEXT = 960


def sections(text):
    title, start, lines = "Introduction", 1, []
    for i, line in enumerate(text.splitlines(), 1):
        if re.match(r"^#{1,6}\s+", line):
            if lines:
                yield f"line {start}: {title}", "\n".join(lines)
            title, start, lines = line.lstrip("# ").strip()[:160], i, []
        else:
            lines.append(line)
    if lines:
        yield f"line {start}: {title}", "\n".join(lines)


def operations(spec):
    if not isinstance(spec, dict) or not str(spec.get("openapi", "")).startswith("3."):
        raise ValueError("Expected an OpenAPI 3 document")
    for route, methods in spec["paths"].items():
        for verb, op in methods.items():
            if verb not in ("get", "put", "post", "delete", "patch", "head", "options", "trace"):
                continue
            name = f"{verb.upper()} {route}"
            fields = [name, *(op.get(k, "") for k in ("operationId", "summary", "description"))]
            for status, value in op.get("responses", {}).items():
                fields.append(f"{status}: {value.get('description', '')}")
            yield name, " ".join(fields)


def extract(ext, raw):
    if ext in (".md", ".txt"):
        yield from sections(raw.decode("utf-8-sig"))
    elif ext == ".pdf":
        from pypdf import PdfReader
        reader = PdfReader(BytesIO(raw))
        if reader.is_encrypted or len(reader.pages) > 200:
            raise ValueError("Unsupported PDF")
        for i, page in enumerate(reader.pages, 1):
            yield f"page {i}", page.extract_text()
    elif ext == ".docx":
        from docx import Document
        from docx.table import Table
        with ZipFile(BytesIO(raw)) as archive:
            if sum(i.file_size for i in archive.infolist()) > 32*1024*1024:
                raise ValueError("Word archive too large")
        for i, block in enumerate(Document(BytesIO(raw)).iter_inner_content(), 1):
            if isinstance(block, Table):
                for j, row in enumerate(block.rows, 1):
                    yield f"block {i}, row {j}", " | ".join(c.text for c in row.cells)
            else:
                yield f"block {i}", block.text
    elif ext in (".json", ".yaml", ".yml"):
        import yaml
        yield from operations(json.loads(raw) if ext == ".json" else yaml.safe_load(raw))
    else:
        raise ValueError("Unsupported document type")


def chunks(text):
    text = " ".join(text.split())
    while len(text) > MAX_TEXT:
        end = text.rfind(" ", MAX_TEXT//2, MAX_TEXT)
        if end < 0:
            end = MAX_TEXT
        yield text[:end]
        text = text[end:].lstrip()
    if text:
        yield text


def ingest(root, sources, nodes):
    root = root.resolve()
    if not isinstance(sources, list) or not 1 <= len(sources) <= 100:
        raise ValueError("Expected 1–100 documents")
    seen, passages = set(), []
    total = 0
    for source in sources:
        if set(source) not in ({"file", "nodes"}, {"file", "nodes", "checks"}):
            raise ValueError("Expected file and nodes")
        name, links = source["file"], source["nodes"]
        checks = source.get("checks", [])
        if (not isinstance(checks, list) or len(checks) > 20
                or any(not re.fullmatch(r"[a-z][a-z0-9_-]{0,63}", check) for check in checks)):
            raise ValueError("Invalid diagnostic check")
        if (not isinstance(links, list) or not links or not set(links) <= nodes
                or len(links) != len(set(links)) or Path(name).is_absolute()
                or "\\" in name or ":" in name or ".." in Path(name).parts):
            raise ValueError("Invalid source or service mapping")
        path = (root/name).resolve(strict=True)
        if not path.is_relative_to(root) or path in seen or not path.is_file():
            raise ValueError("Expected a unique local file inside the package")
        seen.add(path)
        with path.open("rb") as stream:
            raw = stream.read(MAX_FILE+1)
        total += len(raw)
        if len(raw) > MAX_FILE or total > 32*1024*1024:
            raise ValueError("Document budget exceeded")
        checksum = sha256(raw).hexdigest()
        prior = len(passages)
        try:
            for locator, text in extract(path.suffix.lower(), raw):
                for index, content in enumerate(chunks(text), 1):
                    part = dict(file=name, sha256=checksum, locator=locator, part=index,
                                nodes=sorted(links), checks=sorted(set(checks)), text=content)
                    passages.append(dict(id=digest(part), **part))
                    if len(passages) > MAX_PASSAGES:
                        raise ValueError("Too many passages")
        except Exception as exc:
            raise ValueError(f"Cannot extract {name}") from exc
        if len(passages) == prior:
            raise ValueError(f"No text extracted from {name}")
    return passages
