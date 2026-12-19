"""Guard against leakage, false claims of validation and changes to fallback behaviour."""

import json
import os
from datetime import date

import numpy as np
import pytest
from scipy.special import expit
from fastapi.testclient import TestClient

from backend.main import app
from ml.entities import extract
from ml.evidence import FIELDS, build_reuse, digest, vector
from ml.lab import render
from ml.predict_study import PILOT
from ml.study import fit, read, split, MANIFEST, OUTPUT

client = TestClient(app)


@pytest.fixture(autouse=True)
def local(monkeypatch):
    for k in (
        "VERIFY_RDAP",
        "VERIFY_JOB_BOARDS",
        "ADMIN_TOKEN",
        "DISTILBERT_MODEL_PATH",
        "EVIDENCE_MODEL",
        "FUSION_REPORT",
        "REVIEWED_FUSION_SHA256",
    ):
        monkeypatch.delenv(k, raising=False)


def submit(text, model="distilbert", pic=None):
    res = client.post(
        "/api/analyze",
        data=dict(text=text, model=model),
        files={"screenshot": ("example.png", pic, "image/png")} if pic else None,
    )
    assert res.status_code == 200
    return res.json()


def test_freeze_and_input_integrity(tmp_path):
    rows = read(MANIFEST)
    info = json.loads((OUTPUT / "split.json").read_text())
    assert len(rows) == 122 and len(info["groups"]) == 66
    assert info["manifest_sha256"] == digest(MANIFEST.read_bytes())
    assert split(rows[::-1]) == info["groups"]
    assert all(r.representation == "normalized_claim" for r in rows)
    for key in ("group_id", "label"):
        item = rows[0].model_copy(
            update={
                key: "another" if key == "group_id" else "unconfirmed",
                "provenance": "https://example.org/case",
                "case_id": "other",
            }
        )
        p = tmp_path / "cases.jsonl"
        p.write_text(rows[0].model_dump_json() + "\n" + item.model_dump_json())
        with pytest.raises(ValueError):
            read(p)


def test_ner_and_structured_priority():
    msg = "Hi Yash, this is Priya Sharma from ABC Technologies. We have shortlisted you for a Software Developer position in Pune."
    assert extract(msg) == dict(
        company_names=["ABC Technologies"],
        recruiter_names=["Priya Sharma"],
        roles=["Software Developer"],
        locations=["Pune"],
    )
    assert submit(msg, "baseline")["sources"]["text"]["recruiter_names"] == [
        "Priya Sharma"
    ]
    assert submit("Company: Infosys\n" + msg, "baseline")["sources"]["text"][
        "company_names"
    ] == ["Infosys"]


def body(p=0.5):
    return dict(
        text_model_used="distilbert",
        text_fraud_score=p,
        extracted_entities={"domains": ["apply.example.org"]},
        evidence=[],
        checks=[],
        sources={},
        ocr_text=None,
        risk_score=20,
    )


def test_features_and_reuse():
    b = body()
    assert vector(b, "") == [0.5, 0, 0, 0, 0, 0, 0, 0]
    assert not build_reuse([("one", "fraudulent", b)] * 3)
    groups = [("one", "fraudulent", b), ("two", "fraudulent", b)]
    known = build_reuse(groups)
    assert known == [digest("example.org")]
    assert not build_reuse(groups + [("other", "genuine", b)])
    b.update(
        checks=[
            dict(code="company", status="matched"),
            dict(code="official_domain", status="mismatch"),
        ],
        sources={"text": {"roles": ["Sales"]}, "screenshot": {"roles": ["Accounting"]}},
        ocr_text="Accounting",
        evidence=[dict(code="upfront_fee"), dict(code="no_interview")],
    )
    assert vector(b, "Sales", known) == pytest.approx(
        [0.5, 1 / 6, 1 / 3, 1, 1, 1, 1, 1]
    )
    b["checks"].append(dict(code="rdap", status="read", observed_value="2026-12-01"))
    assert vector(b, "Sales", as_of=date(2026, 12, 17))[6] == 1
    assert vector(b, "Sales", as_of=date(2026, 1, 1))[6] == 0
    b["text_model_used"] = "baseline"
    with pytest.raises(ValueError):
        vector(b, "Sales")


def test_holdout_does_not_set_weights_or_thresholds():
    rows = read(MANIFEST)
    groups = split(rows)
    rng = np.random.default_rng(43)
    obs = {
        r.case_id: body(
            float(rng.uniform(0.1, 0.6) + (0.3 if r.label == "fraudulent" else 0))
        )
        for r in rows
    }
    initial = fit(rows, obs, groups)
    for r in rows:
        if groups[r.group_id] == "test":
            obs[r.case_id] = body(0.99)
            r.label = "fraudulent" if r.label == "genuine" else "genuine"
    changed = fit(rows, obs, groups)
    for k in ("coefficients", "intercept", "calibration", "thresholds", "reuse"):
        assert initial[k] == changed[k]
    assert initial["test_predictions"] != changed["test_predictions"]


def test_model_parity_and_no_accidental_promotion(monkeypatch):
    model = json.loads(PILOT.read_text())
    monkeypatch.setenv("REVIEWED_FUSION_SHA256", digest(PILOT.read_bytes()))
    row = next(
        r
        for r in read(MANIFEST)
        if r.case_id == model["test_predictions"][0]["case_id"]
    )
    result = client.post(
        "/api/analyze", data=dict(text=row.text, url=row.url, model="distilbert")
    ).json()
    f = result["fusion"]
    assert f["status"] == "research_only" and result["score_kind"] == "heuristic"
    assert f["estimate"] == pytest.approx(
        model["test_predictions"][0]["probability"], abs=0.0001
    )
    assert f["estimate"] == pytest.approx(
        expit(f["offset"] + sum(f["logit_terms"].values()))
    )
    assert f["band"] == model["test_predictions"][0]["band"]
    assert submit("Hello")["fusion"] is None
    assert submit("Software Engineer", "baseline")["fusion"] is None


def test_malformed_or_incompatible_export(monkeypatch, tmp_path):
    p = tmp_path / "bad.json"
    monkeypatch.setenv("EVIDENCE_MODEL", str(p))
    monkeypatch.setattr("backend.main.screen", lambda *_: (0.5, False, "distilbert"))
    for contents in (
        "{",
        "null",
        json.dumps({**json.loads(PILOT.read_text()), "versions": {}}),
    ):
        p.write_text(contents)
        out = submit("Software Engineer")
        assert out["fusion"] is None and out["score_kind"] == "heuristic"


def test_only_approved_models_can_replace_points(tmp_path, monkeypatch):
    # Hypothetical release metadata lives only inside this temporary unit test.
    p = tmp_path / "candidate.json"
    model = json.loads(PILOT.read_text())
    model.update(
        status="candidate_for_review",
        blockers=[],
        variable_features=list(FIELDS),
        screenshots=10,
    )
    p.write_text(json.dumps(model))
    monkeypatch.setenv("EVIDENCE_MODEL", str(p))
    monkeypatch.setattr("backend.main.screen", lambda *_: (0.5, False, "distilbert"))
    message = "Pay a registration fee of INR 500."
    assert submit(message)["score_kind"] == "heuristic"
    monkeypatch.setenv("REVIEWED_FUSION_SHA256", digest(p.read_bytes()))
    result = submit(message)
    assert result["score_kind"] == "learned_fusion"
    assert result["verdict"] == "Payment requested"
    assert result["score_components"] == []
    assert result["risk_score"] == round(result["fusion"]["estimate"] * 100)
    assert result["risk_band"] == result["fusion"]["band"]
    monkeypatch.setattr("backend.main.read_screenshot", lambda _: "")
    assert submit(message, pic=render("Sample"))["score_kind"] == "heuristic"


@pytest.mark.skipif(
    os.getenv("RUN_TESSERACT_SMOKE") != "1", reason="requires English OCR"
)
def test_full_lab_exercise(monkeypatch):
    monkeypatch.setenv("EVIDENCE_MODEL", str(OUTPUT / "lab.json"))
    result = submit(
        "Role: Developer\nLocation: Pune",
        pic=render("Location: Chennai\nPay a registration fee of INR 900."),
    )
    f = result["fusion"]
    assert result["score_kind"] == "heuristic" and f["status"] == "research_only"
    assert f["synthetic_training_count"] == 20 and set(f["variable_features"]) == set(
        FIELDS
    )
    assert f["inputs"]["ocr_text_conflict"] > 0 and f["inputs"]["entity_conflict"] > 0
    assert f["inputs"]["payment_behaviour"] == 1
