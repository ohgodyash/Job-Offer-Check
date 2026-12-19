"""Train on study campaigns and run the new, separate replication set once."""

from collections import Counter
import argparse
import json
from pathlib import Path

import numpy as np
from scipy.optimize import minimize
from scipy.special import expit
from sklearn.feature_extraction.text import TfidfVectorizer

from backend.main import VERSIONS
from ml.contact import VERSION, signals
from ml.evidence import digest, FIELDS
from ml.study import observe, read, fit, ROOT
from ml.validated import SOURCE, OUTPUT, verify, bands

EXTERNAL = ROOT / "data/replication/cases.jsonl"
DEST = ROOT / "artifacts/replication"
# Similar templates seen in development. Exclude from all fitting and evaluation.
EXCLUDE = {"who1", "sms6", "pet3"}


class DirectionalLogit:
    """L2 logistic regression. Never reward additional conflicts or payment requests."""

    def fit(self, x, y):
        def loss(w):
            z = x @ w[1:] + w[0]
            residual = expit(z) - y
            value = (np.logaddexp(0, z) - y * z).sum() + 0.5 * np.dot(w[1:], w[1:])
            gradient = np.r_[residual.sum(), x.T @ residual + w[1:]]
            return value, gradient

        bounds = [(None, None)] + [
            (None, 0) if k == "company_verification" else (0, None) for k in FIELDS
        ]
        result = minimize(
            loss, np.zeros(1 + len(FIELDS)), bounds=bounds, jac=True, method="L-BFGS-B"
        )
        if not result.success:
            raise ValueError("Fusion fit did not converge")
        self.intercept_ = result.x[:1]
        self.coef_ = result.x[None, 1:]
        return self

    def decision_function(self, x):
        return x @ self.coef_[0] + self.intercept_[0]

    def predict_proba(self, x):
        p = expit(self.decision_function(x))
        return np.c_[1 - p, p]


def design():
    previous = read(SOURCE)
    fresh = read(EXTERNAL)
    for manifest, records in [(SOURCE, previous), (EXTERNAL, fresh)]:
        verify(manifest, records)
    test = [r for r in fresh if r.case_id not in EXCLUDE]
    if {r.case_id for r in previous} & {r.case_id for r in test} or {
        r.group_id for r in previous
    } & {r.group_id for r in test}:
        raise ValueError("Campaign overlap")

    def hashes(path, rs):
        return {
            digest((path.parent / r.screenshot).read_bytes())
            for r in rs
            if r.screenshot
        }

    if hashes(SOURCE, previous) & hashes(EXTERNAL, test):
        raise ValueError("Image overlap")
    x = TfidfVectorizer(analyzer="char_wb", ngram_range=(4, 5)).fit_transform(
        [r.text for r in previous + test]
    )
    if (x[: len(previous)] @ x[len(previous) :].T).max() > 0.35:
        raise ValueError("Possible repeated external campaign")
    orig = json.loads((OUTPUT / "split.json").read_text())["groups"]
    # The previous test informed development. It is training data in round two.
    groups = {k: ("train" if v == "test" else v) for k, v in orig.items()}
    groups.update({r.group_id: "test" for r in test})
    return previous, test, groups


def fingerprint():
    blobs = []
    for p in [SOURCE, EXTERNAL]:
        blobs.extend([p.read_bytes(), p.with_name("review.jsonl").read_bytes()])
        blobs.extend(
            (p.parent / r.screenshot).read_bytes() for r in read(p) if r.screenshot
        )
    return digest(b"".join(blobs))


def run(out):
    previous, test, groups = design()
    out.mkdir(parents=True, exist_ok=True)
    plan = dict(
        groups=groups,
        manifest_sha256=fingerprint(),
        excluded=sorted(EXCLUDE),
        features=VERSION,
    )
    frozen = out / "split.json"
    if frozen.exists() and json.loads(frozen.read_text()) != plan:
        raise ValueError("Changed evaluation inputs")
    if not frozen.exists():
        frozen.write_text(json.dumps(plan, indent=2) + "\n")
    obs = observe(previous, SOURCE.parent)
    obs.update(observe(test, EXTERNAL.parent))
    rows = previous + test
    result = fit(
        rows,
        obs,
        groups,
        features=signals,
        select=bands,
        estimator=DirectionalLogit(),
        calibration_strength=10.0,
    )
    summary = {}
    for part in ("train", "calibrate", "validate", "test"):
        sub = [r for r in rows if groups[r.group_id] == part and r.case_id in obs]
        vs = np.array(
            [signals(obs[r.case_id], r.text, result["reuse"], r.reviewed) for r in sub]
        )
        summary[part] = dict(
            groups=len({r.group_id for r in sub}),
            pairs=dict(Counter(r.label for r in sub if r.screenshot)),
            nonzero=dict(zip(FIELDS, np.count_nonzero(vs, axis=0).tolist())),
        )
    counts = Counter(x["band"] for x in result["test_predictions"])
    if len(counts) < 3:
        result["blockers"].append("Empty holdout band")
    if len(test) < 20 or len({r.group_id for r in test if r.case_id in obs}) < 10:
        result["blockers"].append("Insufficient held-out cases or groups")
    if result["blockers"]:
        result["status"] = "research_only"
    result.update(
        protocol="replication",
        feature_version=VERSION,
        manifest_sha256=plan["manifest_sha256"],
        versions={
            k: VERSIONS[k]
            for k in ("entities", "rules", "registry", "distilbert", "pipeline")
        },
        omitted=[r.case_id for r in rows if r.case_id not in obs],
        group_count=len(groups),
        counts=dict(Counter(r.label for r in rows)),
        screenshots=sum(bool(r.screenshot) for r in rows),
        study=dict(
            design=summary,
            test_bands=counts,
            readable_pairs=sum(
                bool(obs.get(r.case_id, {}).get("ocr_text")) for r in rows
            ),
        ),
    )
    (out / "fusion.json").write_text(
        json.dumps(result, indent=2, allow_nan=False) + "\n"
    )
    print(result["metrics"], result["blockers"], counts)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--out", type=Path, default=DEST)
    run(parser.parse_args().out)
