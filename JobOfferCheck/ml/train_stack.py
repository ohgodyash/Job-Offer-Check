"""Combine frozen text predictions. No account, domain or OCR labels exist in EMSCAD."""

import json

import numpy as np
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import brier_score_loss
from sklearn.model_selection import StratifiedGroupKFold

from ml.baseline import DEFAULT_MODEL, normalize, score_text
from ml.distilbert import DEFAULT_EXPORT
from ml.portable import score
from ml.train_distilbert import frozen_data, metrics, threshold_for, PHASE2_SPLIT

ROOT = DEFAULT_MODEL.parents[2]
TARGET = ROOT / "artifacts/fusion/text-stack.json"


def features(pair):
    p = np.clip(np.array(pair, dtype=float), 1e-6, 1 - 1e-6)
    return np.log(p / (1 - p))


def run():
    data, meta = frozen_data(
        ROOT / "data/raw/fake_job_postings.csv", DEFAULT_MODEL.parent
    )

    def collect(split):
        rows = data[split]
        scores = []
        groups = []
        for i, (text, _) in enumerate(rows):
            if i % 250 == 0:
                print(split, i, flush=True)
            base = score_text(text, DEFAULT_MODEL)
            if base is None:
                raise ValueError("Missing baseline")
            scores.append([base[0], score(text, DEFAULT_EXPORT)[0]])
            groups.append(normalize(text))
        return features(scores), np.array([int(y) for _, y in rows]), groups

    x, y, groups = collect("validation")
    fit, val = next(
        StratifiedGroupKFold(n_splits=4, shuffle=True, random_state=43).split(
            x, y, groups
        )
    )
    model = LogisticRegression(max_iter=1000, random_state=43).fit(x[fit], y[fit])
    cut = threshold_for(y[val], model.predict_proba(x[val])[:, 1])
    result = dict(
        scope="Historical text only",
        split_sha256=PHASE2_SPLIT,
        data_sha256=meta["dataset_sha256"],
        fit=len(fit),
        threshold_selection=len(val),
        inputs=["baseline_logit", "distilbert_logit"],
        coefficients=model.coef_[0].tolist(),
        intercept=float(model.intercept_[0]),
        threshold=cut,
    )
    x, y, _ = collect("test")
    p = model.predict_proba(x)[:, 1]
    result["test"] = dict(
        **metrics(y, p, cut), brier=float(brier_score_loss(y, p)), count=len(y)
    )
    result["portable_check"] = metrics(
        y,
        1 / (1 + np.exp(-x[:, 1])),
        json.loads((DEFAULT_EXPORT / "screening.json").read_text())["threshold"],
    )
    TARGET.parent.mkdir(exist_ok=True, parents=True)
    TARGET.write_text(json.dumps(result, indent=2))
    print(result)


if __name__ == "__main__":
    run()
