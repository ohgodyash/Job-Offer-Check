"""Train on project-authored English examples. Exact span evaluation uses separate sentences."""

from pathlib import Path
import json
import random
import re
import numpy as np
from sklearn.feature_extraction import DictVectorizer
from sklearn.linear_model import LogisticRegression
from threadpoolctl import threadpool_limits  # type: ignore[import-untyped]
from ml.entities import MODEL, TOKEN, features, load, spans, KINDS

ROOT = Path(__file__).resolve().parents[1] / "data/study"


def parse(example):
    text = ""
    entities = []
    last = 0
    for m in re.finditer(r"\[(ORG|JOB|PER|LOC):([^\]]+)\]", example):
        text += example[last : m.start()]
        entities.append([m[1], len(text), len(text) + len(m[2])])
        text += m[2]
        last = m.end()
    return text + example[last:], entities


def train():
    data = json.loads((ROOT / "ner.json").read_text())
    rng = random.Random(43)
    rows = []
    tags = []
    for template in data["templates"] + data["negative"]:
        for _ in range(34 if "{" in template else 6):
            values = {
                k: f"[{k}:{rng.choice(data[name])}]"
                for k, name in zip(KINDS, ["companies", "people", "roles", "locations"])
            }
            text, truth = parse(template.format(**values))
            tokens = list(TOKEN.finditer(text))
            for i, t in enumerate(tokens):
                tag = "O"
                for k, a, b in truth:
                    if a <= t.start() < b:
                        tag = ("B-" if t.start() == a else "I-") + k
                rows.append(dict.fromkeys(features([w.group() for w in tokens], i), 1))
                tags.append(tag)
    encoder = DictVectorizer()
    x = encoder.fit_transform(rows)
    with threadpool_limits(limits=1):
        clf = LogisticRegression(C=3, max_iter=500).fit(x, tags)
    payload = dict(
        classes=clf.classes_.tolist(),
        bias=clf.intercept_.tolist(),
        weights={
            k: np.round(v, 6).tolist()
            for k, v in zip(encoder.feature_names_, clf.coef_.T)
        },
    )
    MODEL.parent.mkdir(parents=True, exist_ok=True)
    MODEL.write_text(json.dumps(payload, separators=(",", ":")))
    trained = load(MODEL, MODEL.stat().st_mtime_ns)
    expected: set[tuple] = set()
    predicted: set[tuple] = set()
    for i, line in enumerate((ROOT / "ner-eval.txt").read_text().splitlines()):
        text, truth = parse(line)
        expected.update((i, *e) for e in truth)
        predicted.update((i, *e) for e in spans(text, trained))
    scores = {}
    for label in [*KINDS, "overall"]:
        gold = {e for e in expected if label in ("overall", e[1])}
        pred = {e for e in predicted if label in ("overall", e[1])}
        tp = len(pred & gold)
        scores[label] = dict(
            gold=len(gold),
            predicted=len(pred),
            matched=tp,
            precision=tp / max(1, len(pred)),
            recall=tp / len(gold),
            f1=2 * tp / (len(gold) + len(pred)),
        )
    print(scores)
    MODEL.with_name("ner-metrics.json").write_text(
        json.dumps(
            dict(
                scope="Authored English examples, exact character spans before rule merging",
                tokens=len(tags),
                scores=scores,
            ),
            indent=2,
        )
        + "\n"
    )


if __name__ == "__main__":
    train()
