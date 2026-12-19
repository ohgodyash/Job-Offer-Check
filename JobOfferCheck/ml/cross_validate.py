"""Nested campaign validation. Each outer group is predicted once, before refit."""

import json
from collections import Counter
import argparse
from pathlib import Path

import numpy as np
from scipy.special import expit
from sklearn.linear_model import LogisticRegression
from sklearn.model_selection import StratifiedGroupKFold
from sklearn.metrics import (
    brier_score_loss,
    f1_score,
    precision_score,
    recall_score,
    confusion_matrix,
    average_precision_score,
)

from ml.contact import VERSION, signals
from ml.distilbert import DEFAULT_EXPORT
from ml.evidence import FIELDS, build_reuse
from ml.observations import load
from ml.replication import design, DirectionalLogit, fingerprint, ROOT, VERSIONS
from ml.validated import bands

DEST = ROOT / "artifacts/grouped"


def folds(rows, count):
    family = np.array([r.group_id for r in rows])
    strata = [r.label + str(bool(r.screenshot)) for r in rows]
    split = StratifiedGroupKFold(count, shuffle=True, random_state=43)
    for train, hold in split.split(np.zeros(len(rows)), strata, family):
        if set(family[train]) & set(family[hold]):
            raise ValueError("Family overlap")
        yield [rows[i] for i in train], [rows[i] for i in hold]


def labels(rows):
    return np.array([int(r.label == "fraudulent") for r in rows])


def matrix(rows, obs, history):
    return np.array(
        [signals(obs[r.case_id], r.text, history, r.reviewed) for r in rows]
    )


def fit_base(rows, obs):
    records = [(r.group_id, r.label, obs[r.case_id]) for r in rows]
    prior = {
        key: build_reuse(row for row in records if row[0] != key)
        for key in {r.group_id for r in rows}
    }
    x = np.array(
        [signals(obs[r.case_id], r.text, prior[r.group_id], r.reviewed) for r in rows]
    )
    return DirectionalLogit().fit(x, labels(rows)), build_reuse(records), x


def fit_protocol(rows, obs):
    # Inner, campaign-disjoint predictions estimate logit scale without fitting
    # on the case's own outcome. One inner fold is reserved for cutoffs.
    logits: dict[str, float] = {}
    inner = list(folds(rows, 4))
    for train, hold in inner:
        base, history, _ = fit_base(train, obs)
        logits.update(
            zip(
                [r.case_id for r in hold],
                base.decision_function(matrix(hold, obs, history)),
                strict=True,
            )
        )
    calibration, validation = inner[0]

    def scores(part):
        return np.array([logits[r.case_id] for r in part])[:, None]

    cal = LogisticRegression(C=1.0, max_iter=1000).fit(
        scores(calibration), labels(calibration)
    )
    thresholds = bands(labels(validation), cal.predict_proba(scores(validation))[:, 1])
    if not thresholds or cal.coef_[0, 0] <= 0:
        raise ValueError("Invalid calibration or risk thresholds")
    base, history, x = fit_base(rows, obs)
    return base, history, x, cal, thresholds


def summary(y, predicted, prob):
    tn, fp, fn, tp = confusion_matrix(y, predicted, labels=[0, 1]).ravel().tolist()
    return dict(
        cases=len(y),
        fraudulent=int(y.sum()),
        precision=float(precision_score(y, predicted, zero_division=0)),
        recall=float(recall_score(y, predicted)),
        f1=float(f1_score(y, predicted)),
        average_precision=float(average_precision_score(y, prob)),
        false_positives=fp,
        false_positive_rate=fp / (fp + tn),
        confusion_matrix=[[tn, fp], [fn, tp]],
    )


def run(out):
    earlier, later, _ = design()
    rows = earlier + later
    obs = load(earlier, later)
    if set(obs) != {r.case_id for r in rows}:
        raise ValueError("Unscored cases")
    out.mkdir(exist_ok=True, parents=True)
    parts = list(folds(rows, 5))
    plan = dict(
        manifest_sha256=fingerprint(),
        feature_version=VERSION,
        folds=[sorted({r.group_id for r in hold}) for _, hold in parts],
    )
    frozen = out / "split.json"
    if frozen.exists() and json.loads(frozen.read_text()) != plan:
        raise ValueError("Changed data or fold assignment")
    if not frozen.exists():
        frozen.write_text(json.dumps(plan, indent=2) + "\n")
    warnings = []
    results = []
    details = []
    for number, (train, hold) in enumerate(parts):
        base, history, _, cal, cut = fit_protocol(train, obs)
        features = matrix(hold, obs, history)
        scores = base.decision_function(features)
        probabilities = cal.predict_proba(scores[:, None])[:, 1]
        truth = labels(hold)
        if {r.label for r in hold if r.screenshot and obs[r.case_id]["ocr_text"]} != {
            "genuine",
            "fraudulent",
        }:
            warnings.append("Missing readable pairs for a class in an outer fold")
        for r, raw, p in zip(hold, expit(scores), probabilities, strict=True):
            results.append(
                dict(
                    case_id=r.case_id,
                    fold=number,
                    label=int(r.label == "fraudulent"),
                    probability=float(p),
                    raw=float(raw),
                    base_rate=float(labels(train).mean()),
                    band="high" if p >= cut[1] else "medium" if p >= cut[0] else "low",
                )
            )
        details.append(
            dict(
                fold=number,
                groups=len(plan["folds"][number]),
                thresholds=cut,
                metrics=summary(truth, probabilities >= cut[1], probabilities),
            )
        )
    y = np.array([r["label"] for r in results])
    p = np.array([r["probability"] for r in results])
    flags = np.array([r["band"] == "high" for r in results])
    fixed = np.array([obs[r["case_id"]]["risk_score"] / 100 for r in results])
    bert = np.array([obs[r["case_id"]]["text_fraud_score"] for r in results])
    screen = json.loads((DEFAULT_EXPORT / "screening.json").read_text())["threshold"]
    metrics = dict(
        fusion=summary(y, flags, p),
        distilbert=summary(y, bert >= screen, bert),
        heuristic=summary(y, fixed >= 0.6, fixed),
    )
    fm = metrics["fusion"]
    fm.update(
        brier=float(brier_score_loss(y, p)),
        uncalibrated_brier=float(brier_score_loss(y, [r["raw"] for r in results])),
        constant_brier=float(brier_score_loss(y, [r["base_rate"] for r in results])),
    )
    if fm["brier"] >= min(fm["constant_brier"], fm["uncalibrated_brier"]):
        warnings.append("Calibration did not beat both references")
    if fm["f1"] < max(metrics[k]["f1"] for k in ["distilbert", "heuristic"]):
        warnings.append("Lower F1 than comparison model")
    counts = Counter(r["band"] for r in results)
    if len(counts) < 3:
        warnings.append("Empty held-out band")
    base, history, x, cal, cut = fit_protocol(rows, obs)
    varied = [name for name, col in zip(FIELDS, x.T, strict=True) if np.ptp(col) > 1e-8]
    if len(varied) != len(FIELDS):
        warnings.append("Constant training features")
    images = {r.case_id for r in rows if r.screenshot}
    paired = np.array([r["case_id"] in images for r in results])
    if any(not obs[k]["ocr_text"] for k in images):
        warnings.append("Unreadable images")
    model = dict(
        schema=1,
        protocol="grouped",
        feature_version=VERSION,
        manifest_sha256=plan["manifest_sha256"],
        synthetic_training_count=0,
        variable_features=varied,
        coefficients=dict(zip(FIELDS, base.coef_[0].tolist())),
        intercept=float(base.intercept_[0]),
        calibration=dict(
            slope=float(cal.coef_[0, 0]), intercept=float(cal.intercept_[0])
        ),
        thresholds=cut,
        reuse=history,
        metrics=metrics,
        test_predictions=results,
        screenshots=len(images),
        group_count=len({r.group_id for r in rows}),
        counts=dict(Counter(r.label for r in rows)),
        omitted=[],
        study=dict(
            outer=details,
            test_bands=counts,
            paired=summary(y[paired], flags[paired], p[paired]),
            unpaired=summary(y[~paired], flags[~paired], p[~paired]),
        ),
        blockers=warnings,
        status="research_only" if warnings else "candidate_for_review",
        versions={
            k: VERSIONS[k]
            for k in ("entities", "rules", "registry", "distilbert", "pipeline")
        },
    )
    (out / "fusion.json").write_text(
        json.dumps(model, indent=2, allow_nan=False) + "\n"
    )
    print(metrics, counts, warnings, cut)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--out", type=Path, default=DEST)
    run(parser.parse_args().out)
