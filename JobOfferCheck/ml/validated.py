"""Frozen study of original source excerpts with verifiable image provenance."""

from collections import Counter
import json
from pathlib import Path
import sys
from urllib.parse import urlsplit

import numpy as np
from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.metrics import f1_score

from ml.evidence import FIELDS, digest, vector
from ml.study import ROOT, SPLITS, split, train

SOURCE = ROOT / "data/evidence/cases.jsonl"
OUTPUT = ROOT / "artifacts/evidence"
REVIEW = SOURCE.with_name("review.jsonl")
WEIGHTS = dict(train=0.5, calibrate=0.15, validate=0.15, test=0.2)
# Set before evaluating. Keep the only documented cross-domain contact,
# private-messaging, disposable reply-to and employer verification examples in fit.
RESERVE = ("tata", "tiktok", "wipro", "research")
LABEL = {
    "issuer_pdf": "genuine",
    "job_page": "genuine",
    "issuer_fraud_bulletin": "fraudulent",
    "reported_message": "fraudulent",
    "published_screenshot": "fraudulent",
}


def verify(path, rows, *, cache=None):
    review = path.with_name("review.jsonl")
    notes = [json.loads(line) for line in review.read_text().splitlines()]
    by_id = {n["case_id"]: n for n in notes}
    if len(notes) != len(rows) or set(by_id) != {r.case_id for r in rows}:
        raise ValueError("Mismatched evidence register")
    for r in rows:
        n = by_id[r.case_id]
        if (
            r.representation != "original"
            or n["label"] != r.label
            or LABEL.get(n["kind"]) != r.label
            or n["source"] != r.provenance
            or n["text_sha256"] != digest(r.text)
            or n["campaign"] != r.group_id
            or n["input_url"] != r.url
            or (r.url and urlsplit(r.url).hostname != urlsplit(r.provenance).hostname)
            or n["image_sha256"]
            != (
                digest((path.parent / r.screenshot).read_bytes())
                if r.screenshot
                else None
            )
        ):
            raise ValueError("Changed case or inconsistent evidence: " + r.case_id)
        if cache:
            for key in ("source", "asset"):
                p = (cache / n[key + "_file"]).resolve()
                if (
                    not p.is_relative_to(cache.resolve())
                    or digest(p.read_bytes()) != n[key + "_sha256"]
                ):
                    raise ValueError("Changed source: " + r.case_id)
    # Near-identical excerpts must share a split group even if their images differ.
    x = TfidfVectorizer(analyzer="char_wb", ngram_range=(4, 5)).fit_transform(
        [r.text for r in rows]
    )
    for i, j in zip(*np.where(np.triu((x @ x.T).toarray(), 1) > 0.60)):
        if rows[i].group_id != rows[j].group_id:
            raise ValueError(
                "Review related offers: " + rows[i].case_id + " " + rows[j].case_id
            )
    return Counter(n["kind"] for n in notes)


def assign(path, rows):
    verify(path, rows)
    # Preserve campaigns, balance each of four label / image strata.
    strata = [
        r.model_copy(
            update={"label": r.label + ("-image" if r.screenshot else "-text")}
        )
        for r in rows
    ]
    return split(strata, reserve=RESERVE, weights=WEIGHTS)


def bands(y, probabilities):
    # Midpoints avoid equating exact scores of one validation record with a boundary.
    v = np.unique(probabilities)
    mids = (v[1:] + v[:-1]) / 2
    choices = []
    minimum = max(2, int(np.ceil(0.12 * len(y))))
    for low in mids:
        flag = probabilities >= low
        balanced = (flag[y == 1].mean() + (~flag[y == 0]).mean()) / 2
        for high in mids:
            if high - low < 0.10:
                continue
            top = probabilities >= high
            if min(sum(~flag), sum(flag & ~top), sum(top)) < minimum:
                continue
            choices.append((balanced + f1_score(y, top), high - low, low, high))
    if not choices:
        return None
    return list(map(float, max(choices)[2:]))


def audit(model, path, rows, groups, obs):
    parts = {}
    for s in SPLITS:
        subset = [r for r in rows if groups[r.group_id] == s and r.case_id in obs]
        parts[s] = dict(
            groups=len({r.group_id for r in subset}),
            images=dict(Counter(r.label for r in subset if r.screenshot)),
            feature_support=dict(
                zip(
                    FIELDS,
                    np.count_nonzero(
                        [
                            vector(obs[r.case_id], r.text, model["reuse"], r.reviewed)
                            for r in subset
                        ],
                        axis=0,
                    ).tolist(),
                )
            ),
        )
    test = model["test_predictions"]
    ids = {r.case_id for r in rows if r.screenshot}
    counts = Counter(x["band"] for x in test)
    if len(counts) < 3:
        model["blockers"].append("Empty holdout band")
    if (
        len(test) < 20
        or len(
            {
                r.group_id
                for r in rows
                if groups[r.group_id] == "test" and r.case_id in obs
            }
        )
        < 10
    ):
        model["blockers"].append("Insufficient held-out cases or groups")
    model["study"] = dict(
        sources=verify(path, rows),
        review_sha256=digest(path.with_name("review.jsonl").read_bytes()),
        design=parts,
        test_bands=counts,
        paired_test_count=sum(x["case_id"] in ids for x in test),
        readable_pairs=sum(
            bool(r.screenshot and obs.get(r.case_id, {}).get("ocr_text")) for r in rows
        ),
    )


if __name__ == "__main__":
    import argparse

    parser = argparse.ArgumentParser()
    parser.add_argument("--out", type=Path, default=OUTPUT)
    parser.add_argument("--verify-sources", action="store_true")
    args = parser.parse_args()
    if args.verify_sources:
        from ml.study import read

        print(verify(SOURCE, read(SOURCE), cache=ROOT / ".local/collection"))
    else:
        train(SOURCE, args.out, protocol=sys.modules[__name__])
