"""Offline, group-held-out evaluation of the frozen text model and fusion methods."""

import argparse
import hashlib
import json
import os
from collections import Counter
from contextlib import nullcontext
from pathlib import Path
from tempfile import NamedTemporaryFile
from typing import Literal
from unittest.mock import patch

import numpy as np
from fastapi.testclient import TestClient
from pydantic import BaseModel, ConfigDict, Field, model_validator
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import (
    auc,
    average_precision_score,
    brier_score_loss,
    confusion_matrix,
    f1_score,
    precision_recall_curve,
    precision_score,
    recall_score,
)
from sklearn.model_selection import StratifiedGroupKFold

from backend.main import app, VERSIONS
from ml.fusion import FEATURES, vector
from ml.baseline import DEFAULT_MODEL, normalize

ROOT = Path(__file__).resolve().parents[1]
SEED = 43


class Case(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    case_id: str = Field(min_length=1)
    group_id: str = Field(min_length=1)
    origin: Literal["real", "synthetic"]
    label: Literal["genuine", "fraudulent", "unconfirmed"]
    rationale: str = Field(min_length=1)
    provenance: str = Field(min_length=1)
    text: str = ""
    url: str = ""
    screenshot: str = ""
    expected_checks: dict[str, str]
    provider_responses: dict[str, dict] = Field(default_factory=dict)

    @model_validator(mode="after")
    def has_input(self):
        if not any([self.text, self.url, self.screenshot]):
            raise ValueError("Missing redacted offer input")
        return self


def digest(data):
    return hashlib.sha256(data).hexdigest()


def read_cases(path):
    cases = [
        Case.model_validate_json(line)
        for line in path.read_text().splitlines()
        if line.strip()
    ]
    ids, images = set(), {}
    owners: dict[tuple[str, str], str] = {}
    for c in cases:
        if c.case_id in ids:
            raise ValueError(f"Repeated ID {c.case_id}")
        ids.add(c.case_id)
        fingerprints = []
        if c.text:
            fingerprints.append(("text", normalize(c.text)))
        if c.screenshot:
            pic = (path.parent / c.screenshot).resolve()
            if not pic.is_relative_to(path.parent.resolve()):
                raise ValueError("Screenshot must be inside the case directory")
            images[c.case_id] = pic.read_bytes()
            fingerprints.append(("image", digest(images[c.case_id])))
        if not c.text and not c.screenshot:
            fingerprints.append(("url", c.url))
        for key in fingerprints:
            if owners.setdefault(key, c.group_id) != c.group_id:
                raise ValueError("Identical input appears under multiple groups")
    return cases, images


def observe(c, image):
    # Case labels, rationales, expected checks and provenance never enter the app.
    def replay(endpoint):
        if endpoint not in c.provider_responses:
            raise ValueError("No archived provider response")
        return c.provider_responses[endpoint]

    env = dict(
        TEXT_MODEL="baseline",
        ADMIN_TOKEN="",
        FUSION_REPORT="",
        BASELINE_MODEL_PATH=str(DEFAULT_MODEL),
        VERIFY_JOB_BOARDS="1",
        VERIFY_RDAP="1",
    )
    registries = (
        json.loads((ROOT / "tests/fixtures/companies.json").read_text())
        if c.origin == "synthetic"
        else None
    )
    registry = (
        patch("backend.verification.REGISTRY", registries)
        if registries is not None
        else nullcontext()
    )
    with (
        patch.dict(os.environ, env),
        patch("backend.verification.fetch_json", replay),
        registry,
    ):
        files = (
            {"screenshot": ("redacted.png", image, "application/octet-stream")}
            if image
            else None
        )
        result = TestClient(app).post(
            "/api/analyze", data={"text": c.text, "url": c.url}, files=files
        )
        result.raise_for_status()
        body = result.json()
    checks = {x["code"]: x["status"] for x in body["checks"]}
    text_score = body["text_fraud_score"]
    return dict(
        features=vector(body),
        text=text_score,
        heuristic=body["risk_score"],
        checks=checks,
        evidence=body["evidence"],
        discrepancies={
            k: v for k, v in c.expected_checks.items() if checks.get(k) != v
        },
    )


def freeze(cases, signature, path):
    if path.exists():
        saved = json.loads(path.read_text())
        if (
            saved["signature"] != signature
            or digest(json.dumps(saved["groups"], sort_keys=True).encode())
            != saved["assignment_sha256"]
        ):
            raise ValueError(
                "Inputs changed. Use a new split file for a new dataset version."
            )
        groups = saved["groups"]
    else:
        if (
            len({c.group_id for c in cases}) < 5
            or min(
                Counter(c.label for c in cases).get(k, 0)
                for k in ("fraudulent", "genuine")
            )
            < 5
        ):
            return None
        y = [c.label for c in cases]
        folds = StratifiedGroupKFold(n_splits=5, shuffle=True, random_state=SEED)
        groups = {}
        for i, (_, idx) in enumerate(folds.split(y, y, [c.group_id for c in cases])):
            for j in idx:
                groups[cases[j].group_id] = (
                    "test",
                    "validation",
                    "train",
                    "train",
                    "train",
                )[i]
        path.parent.mkdir(parents=True, exist_ok=True)
        with NamedTemporaryFile(mode="w", dir=path.parent, delete=False) as f:
            json.dump(
                dict(
                    signature=signature,
                    groups=groups,
                    assignment_sha256=digest(
                        json.dumps(groups, sort_keys=True).encode()
                    ),
                ),
                f,
                indent=2,
            )
        try:
            os.link(
                f.name, path
            )  # publish a complete freeze without replacing a prior assignment
        finally:
            Path(f.name).unlink()
    if set(groups) != {c.group_id for c in cases} or set(groups.values()) != {
        "train",
        "validation",
        "test",
    }:
        raise ValueError("Invalid frozen group assignments")
    return groups


def thresholds(y, probabilities):
    # Select low/medium by balanced accuracy for genuine vs flagged; medium/high by fraud F1.
    # Optimize their sum jointly, with distinct cutoffs and at least one validation case per band.
    p = np.asarray(probabilities)
    candidates = np.unique(p)[1:]
    best = None
    best_low = None
    for t in candidates:
        pred = p >= t
        if best_low is not None:
            candidate = (best_low[0] + f1_score(y, pred), best_low[1], float(t))
            if best is None or candidate[0] > best[0]:
                best = candidate
        balanced = (pred[y == 1].mean() + (~pred[y == 0]).mean()) / 2
        if best_low is None or balanced > best_low[0]:
            best_low = balanced, float(t)
    return list(best[1:]) if best else None


def measure(y, scores, cutoff):
    pred = scores >= cutoff
    p, r, _ = precision_recall_curve(y, scores)
    tn, fp, fn, tp = confusion_matrix(y, pred, labels=[0, 1]).ravel().tolist()
    return dict(
        cases=len(y),
        fraudulent=int(y.sum()),
        precision=float(precision_score(y, pred, zero_division=0)),
        recall=float(recall_score(y, pred)),
        f1=float(f1_score(y, pred)),
        pr_auc=float(auc(r, p)),
        average_precision=float(average_precision_score(y, scores)),
        false_positives=fp,
        false_positive_rate=fp / (tn + fp) if (tn + fp) else None,
        confusion_matrix=[[tn, fp], [fn, tp]],
        binary_cutoff=cutoff,
    )


def compare(cases, observed, groups, text_threshold):
    report: dict[str, object] = {}
    if groups is None:
        return dict(status="insufficient_independent_labeled_cases")
    splits = {
        s: [c for c in cases if groups[c.group_id] == s]
        for s in ("train", "validation", "test")
    }
    report["partitions"] = {
        s: dict(
            labels=dict(Counter(c.label for c in cs)),
            groups=len({c.group_id for c in cs}),
        )
        for s, cs in splits.items()
    }
    if any(
        {c.label for c in cs} != {"genuine", "fraudulent"} for cs in splits.values()
    ):
        return dict(**report, status="missing_class_in_frozen_partition")

    def xy(rows):
        return (
            [observed[c.case_id]["features"] for c in rows],
            np.array([int(c.label == "fraudulent") for c in rows]),
        )

    x, y = xy(splits["train"])
    model = LogisticRegression(max_iter=1000, random_state=SEED).fit(x, y)
    x, y = xy(splits["validation"])
    cuts = thresholds(y, model.predict_proba(x)[:, 1])
    if cuts is None:
        return dict(**report, status="unstable_validation_thresholds")
    test = splits["test"]
    paired = [
        c
        for c in test
        if all(observed[c.case_id][k] is not None for k in ("text", "heuristic"))
    ]
    report["coverage"] = dict(
        test=len(test),
        paired=len(paired),
        learned=len(test),
        **{
            k: sum(observed[c.case_id][k] is not None for c in test)
            for k in ("text", "heuristic")
        },
    )
    if {c.label for c in paired} != {"genuine", "fraudulent"}:
        return dict(**report, status="insufficient_common_test_coverage")
    x, y = xy(paired)
    prob = model.predict_proba(x)[:, 1]
    metrics = {}
    for k, cutoff in [("text", text_threshold), ("heuristic", 60)]:
        scores = np.array([observed[c.case_id][k] for c in paired])
        metrics[k] = measure(y, scores, cutoff)
    metrics["learned"] = measure(y, prob, cuts[1])
    metrics["learned"]["brier"] = float(brier_score_loss(y, prob))
    bins = np.minimum((prob * 5).astype(int), 4)
    metrics["learned"]["calibration_bins"] = [
        dict(
            count=int(sum(bins == i)),
            mean_probability=float(prob[bins == i].mean()),
            observed_fraction=float(y[bins == i].mean()),
        )
        for i in range(5)
        if any(bins == i)
    ]
    predictions = [
        dict(
            case_id=c.case_id,
            probability=float(p),
            band="high" if p >= cuts[1] else "medium" if p >= cuts[0] else "low",
        )
        for c, p in zip(paired, prob)
    ]
    return dict(
        **report,
        status="research_comparison",
        threshold_low=cuts[0],
        threshold_high=cuts[1],
        coefficients=dict(zip(FEATURES, model.coef_[0].tolist())),
        intercept=float(model.intercept_[0]),
        predictions=predictions,
        metrics=metrics,
    )


def evaluate(manifest, split_path):
    cases, images = read_cases(manifest)
    real = sorted(
        (c for c in cases if c.origin == "real" and c.label != "unconfirmed"),
        key=lambda c: c.case_id,
    )
    signature = digest(
        json.dumps(
            [(c.model_dump(), digest(images.get(c.case_id, b""))) for c in real],
            sort_keys=True,
        ).encode()
    )
    groups = freeze(real, signature, split_path)
    observed = {c.case_id: observe(c, images.get(c.case_id)) for c in cases}
    baseline_dir = DEFAULT_MODEL.parent
    cutoff = json.loads((baseline_dir / "metrics.json").read_text())["threshold"]
    comparison = compare(real, observed, groups, cutoff)
    return dict(
        deployed_score_kind="heuristic",
        versions={
            k: v
            for k, v in VERSIONS.items()
            if k in ("rules", "registry", "entities", "pipeline", "baseline")
        },
        confirmed_real_cases=len(real),
        real_groups=len({c.group_id for c in real}),
        real_unconfirmed=sum(
            c.origin == "real" and c.label == "unconfirmed" for c in cases
        ),
        synthetic_cases=sum(c.origin == "synthetic" for c in cases),
        manifest_sha256=digest(manifest.read_bytes()),
        baseline_sha256=digest(DEFAULT_MODEL.read_bytes()),
        real_coverage={
            k: sum(observed[c.case_id][k] is not None for c in real)
            for k in ("text", "heuristic")
        },
        comparison=comparison,
        cases=[
            dict(
                case_id=c.case_id,
                origin=c.origin,
                label=c.label,
                group_id=c.group_id,
                text_fraud_score=observed[c.case_id]["text"],
                heuristic_points=observed[c.case_id]["heuristic"],
                **{
                    k: observed[c.case_id][k]
                    for k in ("checks", "evidence", "discrepancies")
                },
            )
            for c in cases
        ],
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--manifest", type=Path, default=Path("data/phase7/cases.jsonl")
    )
    parser.add_argument(
        "--split", type=Path, default=Path("artifacts/fusion/groups.json")
    )
    parser.add_argument(
        "--out", type=Path, default=Path("artifacts/fusion/evaluation.json")
    )
    args = parser.parse_args()
    report = evaluate(args.manifest, args.split)
    args.out.parent.mkdir(parents=True, exist_ok=True)
    with NamedTemporaryFile(mode="w", dir=args.out.parent, delete=False) as f:
        json.dump(report, f, indent=2)
    Path(f.name).replace(args.out)
    print(json.dumps({k: v for k, v in report.items() if k != "cases"}, indent=2))
