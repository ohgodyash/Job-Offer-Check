"""Token classifier for English recruitment messages. Structured fields take precedence."""

import json
import re
from functools import lru_cache
from pathlib import Path
import numpy as np
from scipy.special import softmax

MODEL = Path(__file__).resolve().parents[1] / "artifacts/study/entities.json"
TOKEN = re.compile(r"[\w]+(?:[’'-][\w]+)*|[^\w\s]")
KINDS = {
    "ORG": "company_names",
    "PER": "recruiter_names",
    "JOB": "roles",
    "LOC": "locations",
}


def shape(w):
    if w.isupper():
        return "upper"
    if w.istitle():
        return "title"
    if w.islower():
        return "lower"
    if w.isdigit():
        return "number"
    return "other"


def features(words, i):
    def at(j):
        return words[j] if 0 <= j < len(words) else "#"

    yield "word=" + at(i).lower()
    for d in range(-4, 4):
        w = at(i + d)
        yield f"{d}:{shape(w)}"
        if d:
            yield f"{d}={w.lower()}"
    yield "pair=" + at(i - 1).lower() + "/" + shape(at(i))
    yield "end=" + at(i)[-3:].lower()
    yield "next=" + shape(at(i)) + "/" + at(i + 1).lower()


@lru_cache(maxsize=1)
def load(path, mtime):
    model = json.loads(path.read_text())
    return (
        model["classes"],
        np.array(model["bias"]),
        {k: np.asarray(v) for k, v in model["weights"].items()},
    )


def spans(text, model, min_confidence=0.72):
    classes, bias, weights = model
    tokens = list(TOKEN.finditer(text))
    words = [m.group() for m in tokens]
    if not words:
        return []
    logits = np.tile(bias, (len(words), 1))
    for i in range(len(words)):
        for key in features(words, i):
            if key in weights:
                logits[i] += weights[key]
    probs = softmax(logits, axis=1)
    spans = []
    last = -2
    for i, j in enumerate(probs.argmax(axis=1)):
        tag = classes[j]
        if tag == "O" or probs[i, j] < min_confidence:
            continue
        prefix, kind = tag.split("-")
        if prefix == "B":
            spans.append([kind, tokens[i].start(), tokens[i].end()])
        elif last == i - 1 and spans[-1][0] == kind:
            spans[-1][2] = tokens[i].end()
        else:
            continue
        last = i
    return spans


def extract(text):
    try:
        model = load(MODEL, MODEL.stat().st_mtime_ns)
    except (OSError, ValueError, KeyError):
        return {}
    results: dict[str, list[str]] = {}
    for line in text.splitlines():
        # Labelled fields, addresses and URLs are parsed deterministically.
        if not re.search(r"\s", line) or re.match(r"^\s*[\w ]{1,28}[:=]", line):
            continue
        for kind, start, end in spans(line, model):
            value = line[start:end].strip()
            if not 2 <= len(value) <= 90 or not value[0].isalpha():
                continue
            if kind == "PER" and len(value.split()) < 2:
                continue
            if kind in {"PER", "ORG", "LOC"} and not value[0].isupper():
                continue
            if value.lower() in {
                "hi",
                "hello",
                "we",
                "i",
                "our",
                "dear",
                "you",
                "your",
                "please",
                "company",
                "job",
                "offer",
                "team",
                "hr",
                "thanks",
                "congratulations",
                "india",
            }:
                continue
            group = results.setdefault(KINDS[kind], [])
            if value not in group and len(group) < 8:
                group.append(value)
    return results
