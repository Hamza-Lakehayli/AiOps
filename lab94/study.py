"""Reproducible local scorecards. Never publish private source reports."""

from lab7 import evidence
from ops7.profile import ROOT
from .scorecards import SOURCES,calculate,load


HOME = ROOT/"artifacts/demo/v94"
STUDY = HOME/"scorecards01"
PUBLISHED = ROOT/"docs/evidence/v94-scorecards01.json"


def provenance():
    return dict(code=evidence.code("lab94.scorecards","lab94.study"),sources=SOURCES,
                protocol=evidence.digest(ROOT/"docs/plans/v94-mlops.md"))


def evaluate(verify_originals=False):
    report = calculate(load(verify_originals=verify_originals))
    inputs = provenance()
    saved = evidence.publish(STUDY,inputs,lambda _:report)
    if saved!=report:
        raise ValueError("Recomputed scorecards disagree")
    return dict(seal=evidence.verify(STUDY,inputs),report=report)


def verify():
    result = evaluate()
    if evidence.read(PUBLISHED)!=result:
        raise ValueError("Published scorecards disagree")
    return result
