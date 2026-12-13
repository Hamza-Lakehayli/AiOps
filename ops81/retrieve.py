"""Filter before ranking. No raw events or embeddings leave the local process."""

from collections import Counter
from math import log, sqrt
import sqlite3
import time

from ops8.investigate import JOURNEY, SCOPE
from .catalog import CONTEXT, GUIDES
from .memory import digest, documents, signal_tags

_encoder = None


def supported(case):
    finding = case["finding"]
    if (case["scope"] != SCOPE or case["journey"] != JOURNEY or finding not in CONTEXT
            or case["family"] != CONTEXT[finding][0]
            or set(case["versions"]) != set(CONTEXT[finding][1])):
        return []
    hypotheses = [h for h in case["hypotheses"] if h["code"] == finding and h["status"] == "supported"
                  and not h["missing"] and not h["contradictions"]]
    if len(hypotheses) != 1:
        return []
    allowed = {g.observation for g in GUIDES if g.finding == finding}
    return [f for f in case["evidence"] if f["id"] in hypotheses[0]["support"] and f["code"] in allowed]


def eligible(case, facts, docs, cutoff):
    observations = {f["code"] for f in facts}
    source = digest([case["scope"], case["journey"], case["incident"]])
    for doc in docs:
        if (doc["state"] != "approved" or not 0 < doc["approved_at"] <= cutoff
                or any(case[k] != doc[k] for k in ("scope", "journey", "family", "versions", "finding"))):
            continue
        if doc["kind"] == "runbook" and doc["observation"] in observations:
            yield doc
        elif (doc["kind"] == "incident" and doc["source"] != source
              and doc["resolved_at"] <= doc["approved_at"] and doc["resolved_at"] < case["cutoff"]
              and doc["outcome"] == "recovery_observed" and observations.intersection(doc["observations"])):
            yield doc


def terms(doc):
    words = [doc["family"], doc["finding"]]
    if doc["kind"] == "runbook":
        words += [doc["observation"]]*2 + [doc["purpose"]]
    else:
        words += doc["observations"] + doc["tags"]
    return " ".join(words).replace("_", " ")


def lexical(texts):
    bags = [Counter(s.split()) for s in texts]
    freq = Counter(t for bag in bags for t in bag)
    norms = []
    for bag in bags:
        weights = {k:v*(1+log((len(bags)+1)/(freq[k]+1))) for k,v in bag.items()}
        length = sqrt(sum(v*v for v in weights.values()))
        norms.append({k:v/length for k,v in weights.items()})
    return [sum(v*row.get(k, 0) for k,v in norms[0].items()) for row in norms[1:]]


def semantic(texts):
    from logml.embeddings import encode_messages, load_encoder
    global _encoder
    try:
        if _encoder is None:
            _encoder = load_encoder(device="auto")
        vectors = encode_messages(_encoder, texts)
    except RuntimeError:
        _encoder = load_encoder(device="cpu")
        vectors = encode_messages(_encoder, texts)
    return [float(v @ vectors[0]) for v in vectors[1:]]


def retrieve(home, case, mode="initial", method="lexical"):
    if mode not in ("initial", "current") or method not in ("lexical", "hybrid"):
        raise ValueError("Unsupported retrieval policy")
    cutoff = case["cutoff"] if mode == "initial" else time.time()
    result = dict(mode=mode, cutoff=cutoff, method=method, runbooks=[], incidents=[], authority=False)
    facts = supported(case)
    if not facts:
        return dict(result, status="insufficient_evidence")
    try:
        docs = list(eligible(case, facts, documents(home, cutoff), cutoff))
    except (ValueError, KeyError, TypeError, sqlite3.Error):
        return dict(result, status="library_unavailable")
    if not docs:
        return dict(result, status="no_match")
    query = " ".join([case["family"], case["finding"], *(f["code"] for f in facts),
                      *signal_tags(case)]).replace("_", " ")
    texts = [query, *(terms(doc) for doc in docs)]
    scores = lexical(texts)
    if method == "hybrid":
        try:
            scores = [.6*a+.4*b for a,b in zip(scores, semantic(texts), strict=True)]
        except (ImportError, OSError, RuntimeError, ValueError):
            result["method"] = "lexical_fallback"
    ranked = sorted(zip(scores, docs), key=lambda pair:(-pair[0], -pair[1]["approved_at"], pair[1]["ref"]))
    for score, doc in ranked:
        dest = result[doc["kind"]+"s"]
        if len(dest) >= 3:
            continue
        fields = ("key", "title", "check", "observation", "purpose") if doc["kind"] == "runbook" else (
            "outcome", "seconds_to_recovery", "observations", "tags", "resolved_at")
        hit = {k:doc[k] for k in ("ref", "revision", "approved_at", "versions", *fields)}
        hit["score"] = round(score, 6)
        dest.append(hit)
    return dict(result, status="ready" if result["runbooks"] else "memory_only")
