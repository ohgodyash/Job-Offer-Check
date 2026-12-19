from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from backend.main import app


client = TestClient(app)
sample = Path(__file__).resolve().parents[1] / "docs/phase-3/fee-request.png"


@pytest.mark.parametrize("text,model,total,band", [
    ("Engineering team vacancy.", 0, 0, "low"),
    ("Engineering team vacancy.", .725, 29, "low"),
    ("Engineering team vacancy.", .75, 30, "medium"),
    ("Pay a registration fee.", .60, 59, "medium"),
    ("Pay a registration fee.", .625, 60, "high"),
    ("Act now! Pay a registration fee.\nCompany: Anthropic\nOfficial domain: example.com", 1, 100, "high"),
    ("No registration fee. The application fee is waived.", .1, 4, "low"),
    ("The registration fee policy is under review.", .1, 4, "low"),
])
def test_heuristic_bands(monkeypatch, text, model, total, band):
    monkeypatch.setattr("ml.inference.score_text", lambda *_: (model, model >= .65))
    response = client.post("/api/analyze", data={"text": text})
    assert response.status_code == 200
    result = response.json()
    assert (result["score_kind"], result["risk_score"], result["risk_band"]) == ("heuristic", total, band)
    assert result["score_notice"] == "Provisional score, limited evidence"


@pytest.mark.parametrize("pasted,sources", [("", ["screenshot"]), ("Pay a registration fee.", ["text", "screenshot"])])
def test_screenshot_without_model(monkeypatch, pasted, sources):
    monkeypatch.setattr("ml.inference.score_text", lambda *_: None)
    monkeypatch.setattr("backend.main.read_screenshot", lambda _: "Pay a registration fee. Pay the training fee.")
    result = client.post("/api/analyze", data={"text": pasted},
                         files={"screenshot": ("offer.png", sample.read_bytes(), "image/png")}).json()
    assert (result["risk_score"], result["risk_band"]) == (35, "medium")
    assert result["evidence"][0]["sources"] == sources
    assert {item["code"]: item["points"] for item in result["score_components"]} == {
        "upfront_fee": 35, "text_model": None, "urgency": 0, "company_domain_mismatch": None}


def test_url_only_coverage(monkeypatch):
    monkeypatch.delenv("VERIFY_RDAP", raising=False)
    unknown = client.post("/api/analyze", data={"url": "https://example.com"}).json()
    assert unknown["risk_score"] is unknown["risk_band"] is unknown["score_kind"] is None
    assert all(c["points"] is None for c in unknown["score_components"])
    matched = client.post("/api/analyze", data={"url": "https://www.mongodb.com/company/careers"}).json()
    assert (matched["risk_score"], matched["risk_band"]) == (0, "low")
    assert matched["text_fraud_score"] is None
    assert matched["score_notice"] == "Provisional score, limited evidence"


def test_domain_mismatch_with_unavailable_board(monkeypatch):
    monkeypatch.setattr("ml.inference.score_text", lambda *_: None)
    monkeypatch.delenv("VERIFY_JOB_BOARDS", raising=False)
    result = client.post("/api/analyze", data={"text": "Company: Anthropic\nOfficial domain: example.com\nJob ID: 123"}).json()
    assert result["risk_score"] == 25
    assert next(c for c in result["checks"] if c["code"] == "vacancy")["status"] == "unavailable"
    assert result["evidence"][0]["observed_value"] == "example.com"
