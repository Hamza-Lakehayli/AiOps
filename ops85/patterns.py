"""Mask before retention. Only these structural words can ever enter a template."""

from collections import Counter
import re

WORDS = frozenset("""
info debug warn warning error critical fatal start started stop stopped finished complete completed
success succeeded ok failed failure retry retrying rejected timeout timed out accepted unavailable
request response connection connect closed refused acquired released wait waiting queue queued job task
order user client payment database pool cache hit miss slow delayed duration latency processed processing
received sent read write upload download created updated deleted opened expired cancelled disconnected
recovered ready service worker http get post put patch report export render build dispatch routing
début fin terminé succès erreur incident requête réponse connexion attente reçu envoyé tâche démarré
""".split())
MAX_SHAPES = 64
MAX_TOKENS = 24


def template(message):
    """Unknown words, free values, addresses, paths and key=value pairs collapse to slots."""
    tokens = []
    for raw in message.split():
        word = raw.strip("[]{}():,;.!").lower()
        token = word if word in WORDS else "<*>"
        if token != "<*>" or not tokens or tokens[-1] != "<*>":
            tokens.append(token)
        if len(tokens) == MAX_TOKENS:
            break
    if not tokens:
        return None
    return " ".join(tokens)


def patterns(rows):
    """Only adjacent log observations within the same minute can form an edge."""
    shapes, edges = Counter(), Counter()
    previous = None
    for row in sorted(rows, key=lambda item:item["at"]):
        shape = row["shape"]
        if not shape:
            continue
        shapes[shape] += 1
        if previous and 0 < row["at"]-previous["at"] <= 10:
            edges[previous["shape"]+" → "+shape] += 1
        previous = row
    return dict(templates=dict(shapes.most_common(MAX_SHAPES)), transitions=dict(edges.most_common(MAX_SHAPES)),
                overflow=max(len(shapes), len(edges)) > MAX_SHAPES)


def concerning(shape):
    return bool(shape and re.search(r"\b(?:warn|warning|error|critical|fatal|failed|failure|timeout|"
                                    r"refused|rejected|unavailable|erreur|incident|disconnected)\b", shape))
