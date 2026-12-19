"""Checks for the original-source study, the second study and offline scoring."""

import json

import numpy as np
import pytest

from ml.contact import VERSION, signals
from ml.evidence import FIELDS
from ml.replication import DEST, DirectionalLogit, EXTERNAL, design, fingerprint
from ml.study import read
from ml.validated import SOURCE, verify, bands


@pytest.mark.skipif(not SOURCE.exists(), reason="private study data not bundled")
def test_evidence_review_and_disjoint_replication():
    previous, test, groups = design()
    assert len(previous) == 129 and len(test) == 25
    assert all(groups[r.group_id] != "test" for r in previous)
    assert all(groups[r.group_id] == "test" for r in test)
    assert len({r.provenance for r in previous + test}) == 154
    model = json.loads((DEST / "fusion.json").read_text())
    assert model["feature_version"] == VERSION
    assert model["manifest_sha256"] == fingerprint()
    assert model["variable_features"] == list(FIELDS)
    assert model["synthetic_training_count"] == 0
    assert {r.case_id for r in test} == {
        r["case_id"] for r in model["test_predictions"]
    } | set(model["omitted"])


@pytest.mark.skipif(not EXTERNAL.exists(), reason="private study data not bundled")
def test_source_register_rejects_changed_data():
    rows = read(EXTERNAL)
    rows[0].text += " changed"
    with pytest.raises(ValueError, match="inconsistent evidence"):
        verify(EXTERNAL, rows)


def test_contact_feature_is_mailbox_specific():
    b = dict(
        text_model_used="distilbert",
        text_fraud_score=0.25,
        checks=[],
        sources={},
        evidence=[],
        extracted_entities={"domains": ["realquickemail.com"]},
        ocr_text="a job offer extra words",
    )
    assert signals(b, "a job offer")[4] == 0
    assert signals(b, "a job offer")[6] == 0
    b["extracted_entities"]["emails"] = ["redacted@realquickemail.com"]
    assert signals(b, "a job offer")[6] == 1
    assert signals(b, "work from home and get paid weekly")[1] > 0
    assert signals(b, "internship opportunity")[1] == 0


def test_directional_model_and_thresholds():
    x = np.random.default_rng(22).random((100, 8))
    y = np.array([0, 1] * 50)
    model = DirectionalLogit().fit(x, y)
    assert model.coef_[0, 2] <= 0
    assert np.all(np.delete(model.coef_[0], 2) >= 0)
    assert bands(y, np.linspace(0.4, 0.45, 100)) is None
    p = np.linspace(0.01, 0.99, 100)
    low, high = bands(y, p)
    assert high - low >= 0.1
    assert min(sum(p < low), sum((p >= low) & (p < high)), sum(p >= high)) >= 12
