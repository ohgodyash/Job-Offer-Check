"""The user-facing verdict must remain meaningful independently of raw points."""

from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from backend.main import app

client = TestClient(app)
headers = {"X-Device-Key": "8" * 64}


@pytest.fixture(autouse=True)
def local_only(tmp_path, monkeypatch):
    monkeypatch.setenv("DATABASE_URL", "sqlite:///" + str(tmp_path / "history.sqlite3"))
    monkeypatch.setenv("VERIFY_JOB_BOARDS", "0")
    monkeypatch.setenv("VERIFY_RDAP", "0")
    monkeypatch.delenv("ADMIN_TOKEN", raising=False)
    monkeypatch.setattr("backend.main.screen", lambda *_: (0.1, False, "baseline"))


def analyze(text="", url="", **kwargs):
    r = client.post(
        "/api/analyze",
        data={"text": text, "url": url, "save": "true"},
        headers=headers,
        **kwargs
    )
    assert r.status_code == 200
    return r.json()


@pytest.mark.parametrize(
    "text", ["Hello", "Hello there!", "123", "???", "test test test", "what a nice day"]
)
def test_no_false_reassurance(text):
    r = analyze(text)
    assert r["verdict"] == "Insufficient evidence"
    assert r["risk_score"] is r["text_fraud_score"] is r["risk_band"] is None
    assert all(c["points"] is None for c in r["score_components"])


def test_sensitive_request_precedes_score():
    r = analyze("Send your bank account details.")
    assert r["risk_score"] < 30
    assert r["verdict"] == "Identity or bank details requested"
    assert "private" in r["summary"]
    history = client.get("/api/history", headers=headers)
    assert history.json()[0]["verdict"] == r["verdict"]
    assert "Send your bank account details" not in history.text


def test_urgent_warning_first():
    r = analyze(
        "No interview required. Pay a registration fee of INR 500 within 30 minutes."
    )
    assert r["verdict"] == "Payment requested"
    assert r["summary"].startswith("Do not transfer money.")
    assert r["evidence"][0]["code"] == "upfront_fee"
    assert r["actions"][0] == r["summary"]
    assert (
        analyze("Pay a registration fee. Send your OTP.")["evidence"][0]["code"]
        == "secret_request"
    )


def test_domain_only_history_and_incomplete_screening():
    r = analyze(url="infosys.com")
    assert r["domain_only"] and r["verdict"] == "Domain match only"
    saved = client.get("/api/history", headers=headers).json()[0]
    assert saved["score"] is saved["band"] is None
    assert analyze("Hello", "infosys.com")["risk_score"] is None


def test_no_reassurance_after_ocr_failure(monkeypatch):
    monkeypatch.setattr("backend.main.read_screenshot", lambda _: "")
    files = {
        "screenshot": (
            "test.png",
            Path("data/phase7/flyer.png").read_bytes(),
            "image/png",
        )
    }
    assert (
        analyze("Engineering team vacancy", files=files)["verdict"] == "Partial check"
    )
    assert analyze(files=files)["verdict"] == "Insufficient evidence"


def test_model_flag_independent_of_total(monkeypatch):
    monkeypatch.setattr("backend.main.screen", lambda *_: (0.65, True, "baseline"))
    r = analyze("Engineering team vacancy")
    assert r["risk_score"] == 26 and r["model_flagged"]
    assert r["verdict"] == "Review this offer carefully"


def test_defaults_and_recorded_listing(monkeypatch):
    monkeypatch.setenv("TEXT_MODEL", "stack")
    assert client.get("/api/config").json()["default_model"] == "stack"
    r = analyze("Company: Wipro\nRole: Developer L4\nLocation: Pune\nJob ID: 213714")
    assert r["verdict"] == "No warning signs detected"
    assert any(c["code"] == "vacancy" and c["status"] == "read" for c in r["checks"])
