"""Frozen local Hugging Face encoder and rolling window averages."""

import hashlib
import json
import logging
import re
import sqlite3
from contextlib import closing
from itertools import groupby
from operator import itemgetter
from time import perf_counter

import numpy as np

from .bgl import write_json
from .windows import SPLITS, WINDOW, json_rows, locations_with_events

logger = logging.getLogger(__name__)

MODEL_ID = "sentence-transformers/all-MiniLM-L6-v2"
REVISION = "1110a243fdf4706b3f48f1d95db1a4f5529b4d41"
DIMENSIONS = 384
NORMALIZER = "bgl-text-v1"
IP = re.compile(r"\b(?:\d{1,3}\.){3}\d{1,3}\b")
HEX = re.compile(r"\b0x[0-9a-f]+\b", re.I)
NUMBER = re.compile(r"\b\d+(?:\.\d+)?\b")
LOCATION = re.compile(r"\bR[A-Z0-9]{2}-M[A-Z0-9]+(?:[:-][A-Z0-9]+)*\b", re.I)


def normalize_message(component, message):
    if not message.strip():
        return ""
    text = LOCATION.sub("<LOC>", f"{component}: {message}")
    text = IP.sub("<IP>", text)
    text = HEX.sub("<HEX>", text)
    return " ".join(NUMBER.sub("<NUM>", text).split())


def load_encoder(*, device: str = "cpu"):
    if device not in {"auto", "cpu", "cuda"}:
        raise ValueError("MiniLM device must be 'auto', 'cpu' or 'cuda'")

    import torch

    selected = ("cuda" if torch.cuda.is_available() else "cpu") if device == "auto" else device
    if device == "cuda" and not torch.cuda.is_available():
        raise RuntimeError("MiniLM CUDA requested but PyTorch cannot use a CUDA device; "
                           "check the GPU driver and PyTorch build or select cpu")

    from sentence_transformers import SentenceTransformer

    torch.set_num_threads(2)

    def load(target):
        options = {
            "revision": REVISION, "device": target, "trust_remote_code": False,
            "model_kwargs": {"use_safetensors": True},
        }
        try:
            return SentenceTransformer(MODEL_ID, local_files_only=True, **options)
        except OSError:
            return SentenceTransformer(MODEL_ID, **options)

    try:
        return load(selected)
    except RuntimeError as exc:
        if device != "auto" or selected != "cuda":
            raise
        logger.warning("MiniLM could not load on CUDA; retrying on CPU: %s", exc)
    return load("cpu")


def encode_messages(encoder, messages, batch_size=32):
    values = encoder.encode(
        messages, batch_size=batch_size, normalize_embeddings=True, show_progress_bar=False
    )
    vectors = np.asarray(values, dtype=np.float32)
    if vectors.shape != (len(messages), DIMENSIONS) or not np.isfinite(vectors).all():
        raise ValueError(f"Invalid Hugging Face embedding output shape/values: {vectors.shape}")
    return vectors


def attach_window_embeddings(events, text_vectors, ticks):
    """Rolling mean using all nonempty occurrences strictly earlier than each tick."""
    left = right = count = 0
    total = np.zeros(DIMENSIONS, dtype=np.float64)
    blank = np.zeros(DIMENSIONS, dtype=np.float32)
    for tick in ticks:
        while right < len(events) and events[right][0] < tick:
            vector = text_vectors[right]
            if vector is not None:
                total += vector
                count += 1
            right += 1
        while left < right and events[left][0] < tick - WINDOW:
            vector = text_vectors[left]
            if vector is not None:
                total -= vector
                count -= 1
            left += 1
        yield (total / count).astype(np.float32) if count else blank


def partition_context(events, split_start, split_end):
    """Keep only event-time history available to decisions inside the split."""
    return [event for event in events if split_start - WINDOW <= event[0] < split_end]


def smoke():
    encoder = load_encoder()
    vectors = encode_messages(encoder, ["KERNEL: memory warning", "APP: completed"])
    return {"model": MODEL_ID, "revision": REVISION, "dimensions": vectors.shape[1]}


def embed_windows(out, batch_size=32):
    if batch_size < 1:
        raise ValueError("batch size must be positive")
    splits = json.loads((out / "splits.json").read_text(encoding="utf-8"))
    encoder = load_encoder()
    stats = {}
    # Cache is local to the fixed model/revision/normalizer of this invocation.
    cache = {}
    total_encoding_seconds = 0.0
    for split in SPLITS:
        started = perf_counter()
        count = splits["counts"][split].get("windows", 0)
        matrix = np.lib.format.open_memmap(
            out / f"embeddings.{split}.f32.npy", mode="w+", dtype=np.float32, shape=(count, DIMENSIONS)
        )
        decisions_path = out / f"decisions.{split}.jsonl"
        decisions = iter(groupby(json_rows(decisions_path), key=itemgetter(0)))
        next_location, rows = next(decisions, (None, None))
        index = 0
        novel = 0
        with closing(sqlite3.connect(out / "bgl.sqlite")) as db:
            for location, events in locations_with_events(db, splits["cohort_percent"]):
                if next_location != location:
                    continue
                # Only encode the slice authorized for this chronological partition.
                lo, hi = splits["bounds"][split]
                # Historical observations before a split boundary are available
                # to an online decision; labels and future observations are not.
                events = partition_context(events, lo, hi)
                texts = [normalize_message(row[2], row[3]) for row in events]
                unseen = list(dict.fromkeys(text for text in texts if text and text not in cache))
                novel += len(unseen)
                if unseen:
                    before = perf_counter()
                    cache.update(zip(unseen, encode_messages(encoder, unseen, batch_size), strict=True))
                    total_encoding_seconds += perf_counter() - before
                text_vectors = [cache.get(text) for text in texts]
                ticks = (row[1] for row in rows)
                for vector in attach_window_embeddings(events, text_vectors, ticks):
                    matrix[index] = vector
                    index += 1
                next_location, rows = next(decisions, (None, None))
                if next_location is None:
                    break
        if index != count or next_location is not None:
            raise ValueError(f"Embedding rows do not match {split} decisions: expected {count}, got {index}")
        matrix.flush()
        del matrix
        with decisions_path.open("rb") as stream:
            digest = hashlib.file_digest(stream, "sha256").hexdigest()
        stats[split] = {
            "windows": count, "decision_sha256": digest, "new_unique_messages": novel,
            "wall_seconds": round(perf_counter() - started, 3),
        }
        print(f"{split}: {count:,} windows, {novel:,} new message templates", flush=True)
    result = {
        "model": MODEL_ID, "revision": REVISION, "normalizer": NORMALIZER, "dimensions": DIMENSIONS,
        "cpu_encoding_seconds": round(total_encoding_seconds, 3), "splits": stats,
    }
    write_json(out / "embedding_manifest.json", result)
    return result
