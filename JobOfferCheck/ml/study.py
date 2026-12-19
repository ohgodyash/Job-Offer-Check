"""Reproducible DistilBERT fusion pilot. No external calls and no persistent user records."""

import argparse
import json
import os
import random
from collections import Counter, defaultdict
from datetime import date
from pathlib import Path
from urllib.parse import urlsplit
from unittest.mock import patch

import numpy as np
from fastapi.testclient import TestClient
from scipy.special import expit
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import brier_score_loss
from typing import Literal
from pydantic import Field
from backend.main import app, VERSIONS
from ml.baseline import normalize
from ml.distilbert import DEFAULT_EXPORT
from ml.evidence import FIELDS, vector, build_reuse, digest
from ml.evaluate_fusion import Case, thresholds, measure

ROOT = Path(__file__).resolve().parents[1]
MANIFEST = ROOT / "data/study/claims.jsonl"
OUTPUT = ROOT / "artifacts/study"
SPLITS = {"train": 0.55, "calibrate": 0.15, "validate": 0.15, "test": 0.15}


class StudyCase(Case):
    reviewed: date
    representation: Literal["normalized_claim", "original"]
    label: Literal["genuine", "fraudulent"]
    origin: Literal["real"]
    provenance: str = Field(min_length=12)


def read(path):
    records = []
    ids = set()
    sources = set()
    groups: dict[tuple[str, str], str] = {}
    for line in path.read_text().splitlines():
        if not line.strip():
            continue
        row = StudyCase.model_validate_json(line)
        url = urlsplit(row.provenance)
        if (
            url.scheme != "https"
            or not url.hostname
            or row.provenance in sources
            or row.case_id in ids
        ):
            raise ValueError(
                "Invalid or duplicate evidence reference or case ID: " + row.case_id
            )
        sources.add(row.provenance)
        ids.add(row.case_id)
        keys = []
        if row.url:
            keys.append(("url", row.url.rstrip("/").casefold()))
        if row.text:
            keys.append(("text", normalize(row.text)))
        if row.screenshot:
            image = (path.parent / row.screenshot).resolve()
            if not image.is_relative_to(path.parent.resolve()):
                raise ValueError("Screenshot outside dataset")
            keys.append(("image", digest(image.read_bytes())))
        for key in keys:
            if groups.setdefault(key, row.group_id) != row.group_id:
                raise ValueError("Same input in different groups")
        records.append(row)
    return sorted(records, key=lambda r: r.case_id)


def split(records, *, reserve=(), weights=None):
    """Minimise per-class quota discrepancies while keeping campaign groups intact."""
    weights = weights or SPLITS
    counts = Counter(r.label for r in records)
    grouped: dict[str, Counter[str]] = defaultdict(Counter)
    for r in records:
        grouped[r.group_id][r.label] += 1
    rng = random.Random(43)
    order = sorted(grouped)
    rng.shuffle(order)
    remaining = {
        s: {k: counts[k] * frac for k in counts} for s, frac in weights.items()
    }
    result = {}
    for group in reserve:
        if group not in grouped or group in result:
            raise ValueError("Unknown or duplicate training family")
        result[group] = "train"
        order.remove(group)
        for k, n in grouped[group].items():
            remaining["train"][k] -= n
    for group in sorted(order, key=lambda g: -sum(grouped[g].values())):
        s = max(
            SPLITS,
            key=lambda s: sum(remaining[s][k] * n for k, n in grouped[group].items()),
        )
        result[group] = s
        for k, n in grouped[group].items():
            remaining[s][k] -= n
    return result


def observe(rows, base):
    observed = {}
    env = {
        "TEXT_MODEL": "distilbert",
        "DISTILBERT_MODEL_PATH": str(DEFAULT_EXPORT),
        "FUSION_REPORT": "",
        "EVIDENCE_MODEL": "",
        "VERIFY_JOB_BOARDS": "0",
        "VERIFY_RDAP": "0",
        "VERIFY_COMPANIES": "0",
        "OFFLINE_EVALUATION": "1",
        "ADMIN_TOKEN": "",
        "REVIEWER_TOKEN": "",
    }
    with patch.dict(os.environ, env), TestClient(app) as client:
        for row in rows:
            image = (base / row.screenshot).read_bytes() if row.screenshot else None
            res = client.post(
                "/api/analyze",
                data=dict(text=row.text, url=row.url, model="distilbert"),
                files={"screenshot": ("image.png", image, "application/octet-stream")}
                if image
                else None,
            )
            if res.status_code != 200:
                raise ValueError((row.case_id, res.text[:160]))
            b = res.json()
            if b["text_model_used"] is None:
                continue
            if b["text_model_used"] != "distilbert" or b["score_kind"] != "heuristic":
                raise ValueError(
                    "Expected frozen DistilBERT with fusion disabled during training"
                )
            observed[row.case_id] = b
    return observed


def fit(
    rows,
    obs,
    groups,
    supplements=(),
    *,
    select=thresholds,
    features=vector,
    estimator=None,
    calibration_strength=1.0,
):
    partitions = {
        s: [r for r in rows if groups[r.group_id] == s and r.case_id in obs]
        for s in SPLITS
    }
    sizes = {s: dict(Counter(r.label for r in part)) for s, part in partitions.items()}
    if any(len(counts) != 2 for counts in sizes.values()):
        raise ValueError("Both labels required in each partition")
    training_records = [
        (r.group_id, r.label, obs[r.case_id]) for r in partitions["train"]
    ]
    reuse = build_reuse(training_records)
    # Exclude the entire current campaign when deriving training reuse features.
    prior = {
        group: build_reuse(item for item in training_records if item[0] != group)
        for group in {r.group_id for r in partitions["train"]}
    }

    def xy(s):
        part = partitions[s]
        return (
            np.array(
                [
                    features(
                        obs[r.case_id], r.text, prior.get(r.group_id, reuse), r.reviewed
                    )
                    for r in part
                ]
            ),
            np.array([int(r.label == "fraudulent") for r in part]),
        )

    x, y = xy("train")
    if supplements:
        extra = [vector(b, t, reuse) for t, b, _ in supplements]
        x = np.vstack((x, extra))
        y = np.append(y, [int(f) for _, _, f in supplements])
    model = (
        estimator
        if estimator is not None
        else LogisticRegression(max_iter=1000, random_state=43)
    ).fit(x, y)
    varied = [name for name, col in zip(FIELDS, x.T) if np.ptp(col) > 1e-8]
    xc, yc = xy("calibrate")
    # Fit a regularised Platt sigmoid using scores from previously unseen campaigns.
    logits = model.decision_function(xc)
    if np.ptp(logits) < 1e-9:
        raise ValueError("Calibration logits do not vary")
    cal = LogisticRegression(max_iter=1000, C=calibration_strength).fit(
        logits[:, None], yc
    )
    slope = float(cal.coef_[0, 0])
    shift = float(cal.intercept_[0])

    def predict(features):
        return expit(slope * model.decision_function(features) + shift)

    xv, yv = xy("validate")
    cuts = select(yv, predict(xv))
    if not cuts or not 0 < cuts[0] < cuts[1] < 1:
        raise ValueError("No valid three-band thresholds")
    xt, yt = xy("test")
    raw = model.predict_proba(xt)[:, 1]
    prob = predict(xt)
    base_rate = float(y.mean())
    screening = json.loads((DEFAULT_EXPORT / "screening.json").read_text())
    fixed = np.array([obs[r.case_id]["risk_score"] / 100 for r in partitions["test"]])
    metrics = {
        "distilbert": measure(yt, xt[:, 0], screening["threshold"]),
        "heuristic": measure(yt, fixed, 0.60),
        "fusion": measure(yt, prob, cuts[1]),
    }
    metrics["fusion"].update(
        brier=float(brier_score_loss(yt, prob)),
        uncalibrated_brier=float(brier_score_loss(yt, raw)),
        constant_brier=float(brier_score_loss(yt, np.full(len(yt), base_rate))),
    )
    test_ids = [r.case_id for r in partitions["test"]]
    results = [
        dict(
            case_id=k,
            label=int(label),
            probability=float(p),
            band="high" if p >= cuts[1] else "medium" if p >= cuts[0] else "low",
        )
        for k, p, label in zip(test_ids, prob, yt)
    ]
    reasons = []
    if supplements:
        reasons.append("Training includes synthetic OCR exercises. Never promote.")
    if any(r.representation != "original" for r in rows):
        reasons.append("Includes reconstructed claims")
    if len(obs) != len(rows):
        reasons.append("Unscored inputs need coverage review")
    if len(varied) < len(FIELDS):
        reasons.append("Some training features are constant")
    if any(
        not all(
            any(
                r.screenshot and r.label == label and obs[r.case_id]["ocr_text"]
                for r in part
            )
            for label in ("genuine", "fraudulent")
        )
        for part in partitions.values()
    ):
        reasons.append(
            "Missing readable original screenshots for both labels across partitions"
        )
    if slope <= 0:
        reasons.append("Calibration reverses the ranking")
    if metrics["fusion"]["brier"] >= min(
        metrics["fusion"]["constant_brier"], metrics["fusion"]["uncalibrated_brier"]
    ):
        reasons.append("Calibration has not improved both reference Brier scores")
    if metrics["fusion"]["f1"] < max(
        metrics[m]["f1"] for m in ("distilbert", "heuristic")
    ):
        reasons.append("Held-out F1 trails a comparator")
    return dict(
        schema=1,
        synthetic_training_count=len(supplements),
        coefficients=dict(zip(FIELDS, map(float, model.coef_[0]))),
        intercept=float(model.intercept_[0]),
        calibration=dict(slope=slope, intercept=shift),
        thresholds=cuts,
        reuse=reuse,
        variable_features=varied,
        partitions=sizes,
        test_predictions=results,
        metrics=metrics,
        blockers=reasons,
        status="research_only" if reasons else "candidate_for_review",
    )


def train(path, out, lab=False, *, protocol=None):
    rows = read(path)
    groups = split(rows) if protocol is None else protocol.assign(path, rows)
    out.mkdir(parents=True, exist_ok=True)
    frozen = out / "split.json"
    thumb = digest(
        path.read_bytes()
        + b"".join(
            (path.parent / r.screenshot).read_bytes() for r in rows if r.screenshot
        )
    )
    assignment = dict(manifest_sha256=thumb, groups=groups)
    if frozen.exists() and json.loads(frozen.read_text()) != assignment:
        raise ValueError("Changed dataset or split. Choose a new output directory.")
    if not frozen.exists():
        frozen.write_text(json.dumps(assignment, indent=2) + "\n")
    obs = observe(rows, path.parent)
    training_examples = []
    if lab:
        from ml.lab import exercises

        training_examples = exercises()
    trained = fit(
        rows,
        obs,
        groups,
        training_examples,
        select=protocol.bands if protocol else thresholds,
    )
    if protocol:
        protocol.audit(trained, path, rows, groups, obs)
    trained.update(
        manifest_sha256=thumb,
        versions={
            k: VERSIONS[k]
            for k in ("entities", "rules", "registry", "distilbert", "pipeline")
        },
        omitted=[r.case_id for r in rows if r.case_id not in obs],
        group_count=len(groups),
        counts=dict(Counter(r.label for r in rows)),
        screenshots=sum(bool(r.screenshot) for r in rows),
    )
    if protocol and trained["blockers"]:
        trained["status"] = "research_only"
    target = out / ("lab.json" if lab else "fusion.json")
    target.write_text(json.dumps(trained, indent=2, allow_nan=False) + "\n")
    print(
        {
            k: v
            for k, v in trained.items()
            if k not in ("test_predictions", "reuse", "study")
        }
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--manifest", type=Path, default=MANIFEST)
    parser.add_argument("--out", type=Path, default=OUTPUT)
    parser.add_argument("--lab", action="store_true")
    args = parser.parse_args()
    train(args.manifest, args.out, args.lab)
