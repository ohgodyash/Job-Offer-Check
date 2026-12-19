"""Offer features for the second, independently tested scoring protocol."""

from collections import Counter
from pathlib import Path
import re

from ml.evidence import vector, digest
from ml.baseline import normalize

VERSION = digest(Path(__file__).read_bytes())

# Mild contextual signals only. No university names, job titles, currencies or
# collection formatting are predictive rules on their own.
WEEK = re.compile(r"\b(?:weekly|(?:a|each|every|per) week)\b|/(?:wk|week)\b", re.I)
COMP = re.compile(
    r"\b(?:earn|salary|pay|paid|payment|wages?|income|allowance|compensation|make)\b|(?:[$₹]|INR|Rs\.?)\s*\d",
    re.I,
)
FLEX = re.compile(
    r"\b(?:part[ -]?time|remotely?|convenien\w+|work(?:ing)? (?:from|at) home|flexible|hours? (?:per|a) day)\b",
    re.I,
)
SOLICIT = re.compile(
    r"\b(?:dear (?:students?|applicant|candidate|beneficiary)|you have been (?:selected|offered|chosen)|your (?:cv|resume) has|urgently (?:needed|required)|(?:got|found|received|saw) your (?:details|contact|information)|sharing (?:a |an )?(?:job|employment) opportunity)\b",
    re.I,
)
SWITCH = re.compile(
    r"\b(?:non[ -]?(?:school|official|work)|alternate|alternative|personal|private|regular) (?:e-?mail|address)\b",
    re.I,
)
EASY = re.compile(
    r"\b(?:no (?:prior )?experience (?:is )?(?:needed|required)|don.t need (?:any|to)|easy (?:tasks?|money)|at your (?:own )?convenience|spare time|at (?:your )?leisure)\b",
    re.I,
)


def signals(body, text, reuse=(), as_of=None):
    values = vector(body, text, reuse, as_of)
    ocr = body.get("ocr_text") or ""
    # An excerpt is usually shorter than the accompanying document. Measure
    # contradictory vocabulary only after allowing for the omitted portion.
    a, b = (Counter(normalize(t).split()) for t in (text, ocr))
    size = min(sum(a.values()), sum(b.values()))
    values[4] = 1 - sum((a & b).values()) / size if size else 0.0
    msg = " ".join((text + " " + ocr).split())
    flexible = bool(FLEX.search(msg))
    paid = bool(COMP.search(msg))
    evidence = (
        paid and bool(WEEK.search(msg)),
        flexible and paid,
        flexible and bool(EASY.search(msg)),
        bool(SOLICIT.search(msg)),
        bool(SWITCH.search(msg)),
    )
    values[1] = min(1.0, values[1] + sum(evidence) / len(evidence))
    return values
