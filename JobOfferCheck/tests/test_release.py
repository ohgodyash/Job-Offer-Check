import os
import json
from pathlib import Path
import pytest
from fastapi.testclient import TestClient
from backend import verification
from backend.main import app
from backend.indicators import indicators
from ml.inference import screen
from ml.fusion import FEATURES, research_prediction
from ml.baseline import DEFAULT_MODEL
from ml.portable import wordpieces
from ml.distilbert import DEFAULT_EXPORT

client = TestClient(app)
fixture = Path("data/phase7/flyer.png")
private = {"X-Device-Key": "1" * 64}
reviewer = {"X-Staff-Key": "r" * 32}
admin = {"X-Staff-Key": "a" * 32}


@pytest.fixture(autouse=True)
def offline(tmp_path, monkeypatch):
    monkeypatch.setenv("DATABASE_URL", "sqlite:///" + str(tmp_path / "test.sqlite3"))
    monkeypatch.delenv("ADMIN_TOKEN", raising=False)
    monkeypatch.delenv("REVIEWER_TOKEN", raising=False)
    monkeypatch.setenv("TEXT_MODEL", "baseline")
    monkeypatch.setenv("VERIFY_JOB_BOARDS", "0")
    monkeypatch.setenv("VERIFY_RDAP", "0")


def submit(text="", url="", file=False):
    r = client.post(
        "/api/analyze",
        data={"text": text, "url": url},
        files={"screenshot": ("test.png", fixture.read_bytes(), "image/png")}
        if file
        else None,
    )
    assert r.status_code == 200
    return r.json()


@pytest.mark.skipif(
    os.getenv("RUN_TESSERACT_SMOKE") != "1", reason="requires English OCR"
)
def test_full_flyer():
    r = submit(file=True)
    assert r["risk_band"] == "high"
    assert {"upfront_fee", "no_interview", "salary_context"} <= {
        e["code"] for e in r["evidence"]
    }
    assert "45,000" in r["ocr_text"]
    assert any("transfer" in a for a in r["actions"])


def test_screenshot_conflicts(monkeypatch):
    monkeypatch.setattr(
        "backend.main.read_screenshot",
        lambda _: "Company: TCS\nLocation: Pune\nJob ID: 3333\nPay an application fee of INR 500.",
    )
    r = submit(
        "Company: Infosys\nLocation: Mumbai\nJob ID: 4444\nNo application fee.",
        file=True,
    )
    assert len([e for e in r["evidence"] if e["code"] == "source_conflict"]) == 4
    assert (
        sum(
            x["points"] for x in r["score_components"] if x["code"] == "source_conflict"
        )
        == 15
    )


@pytest.mark.parametrize(
    "message,code",
    [
        ("Send your OTP to proceed.", "secret_request"),
        ("Please share your Aadhaar number.", "identity_request"),
        ("No interview required.", "no_interview"),
        (
            "You are expected to make a refundable cash deposit of Rs. 18000.",
            "upfront_fee",
        ),
        ("Pay INR 1200 within 30 minutes.", "urgency"),
    ],
)
def test_rules(message, code):
    assert code in dict(indicators(message))


@pytest.mark.parametrize(
    "message",
    [
        "Never share your OTP.",
        "Do not pay registration fees.",
        "No application fee is required.",
        "The company will pay INR 25000 per month.",
    ],
)
def test_no_direct_demand(message):
    assert not {"upfront_fee", "secret_request"} & set(dict(indicators(message)))


def test_india():
    r = submit(
        "Selected as a software engineer at Infosys. Contact jobs@agency.example.",
        "infosys.com",
    )
    assert r["extracted_entities"]["company_names"] == ["Infosys"]
    assert "contact_conflict" in [e["code"] for e in r["evidence"]]
    assert any(
        c["code"] == "recruiter" and c["status"] == "unverified" for c in r["checks"]
    )
    assert (
        submit("Company: TCS", "ibegin.tcsapps.com")["checks"][2]["status"] == "matched"
    )
    assert (
        submit("Company: Wipro\nJob ID: 213714\nLocation: Pune")["checks"][4]["status"]
        == "read"
    )


def test_directory(monkeypatch):
    row = dict(
        name="Test Staff",
        email="staff@tcs.com",
        company="TCS",
        source="https://www.tcs.com",
        valid_until="2099-01-01",
    )
    monkeypatch.setattr(verification, "DIRECTORY", [row])

    def status():
        return submit("Company: TCS\nRecruiter: Test Staff\nstaff@tcs.com")["checks"][
            -1
        ]["status"]

    assert status() == "matched"
    row["valid_until"] = "2001-03-01"
    assert status() == "unverified"


def test_history(monkeypatch):
    monkeypatch.setenv("REVIEWER_TOKEN", "r" * 32)
    monkeypatch.setenv("ADMIN_TOKEN", "a" * 32)
    data = {
        "text": "Recruiter: Private Example\nPlease pay INR 500.\nsecret@example.com"
    }
    assert (
        client.post("/api/analyze", data=data, headers=private).json()["saved_id"]
        is None
    )
    assert not client.get("/api/history", headers=private).json()
    data["save"] = "true"
    assert client.post("/api/analyze", data=data).status_code == 401
    first = client.post("/api/analyze", data=data, headers=private).json()["saved_id"]
    assert not client.get("/api/review", headers=reviewer).json()["cases"]
    data["share"] = "true"
    rid = client.post("/api/analyze", data=data, headers=private).json()["saved_id"]
    records = client.get("/api/history", headers=private)
    assert len(records.json()) == 2
    assert all(
        value not in records.text
        for value in ("secret@example.com", "Private Example", "INR 500")
    )
    assert not client.get("/api/history", headers={"X-Device-Key": "2" * 64}).json()
    assert (
        client.delete(
            "/api/history/" + rid, headers={"X-Device-Key": "2" * 64}
        ).status_code
        == 404
    )
    assert client.get("/api/review").status_code == 403
    assert (
        client.put(
            "/api/review/" + first + "?status=reviewed", headers=reviewer
        ).status_code
        == 404
    )
    assert (
        client.put(
            "/api/review/" + rid + "?status=escalated", headers=reviewer
        ).status_code
        == 200
    )
    assert client.put("/api/settings?model=stack", headers=reviewer).status_code == 403
    assert (
        client.put("/api/settings?model=distilbert", headers=admin).status_code == 200
    )
    response = client.get("/api/review", headers=admin).json()
    assert response["model"] == "distilbert" and response["audit"]
    assert response["cases"][0]["review"] == "escalated"
    assert client.delete("/api/history/" + rid, headers=private).status_code == 200
    assert not client.get("/api/review", headers=reviewer).json()["cases"]


def test_portable():
    if not (DEFAULT_EXPORT / "model.safetensors").exists():
        pytest.skip("optional transformer export absent")
    vocab = json.loads((DEFAULT_EXPORT / "tokenizer.json").read_text())["model"][
        "vocab"
    ]
    assert wordpieces("Héllo, world!", vocab, 256) == [101, 7592, 1010, 2088, 999, 102]
    value, _, used = screen("Software Engineer", "distilbert")
    assert used == "distilbert" and value == pytest.approx(0.12882, abs=0.0005)
    if Path("artifacts/fusion/text-stack.json").is_file():
        assert screen("Software Engineer", "stack")[2] == "stack"


def test_research_gate(tmp_path):
    import hashlib

    r = submit("Pay a registration fee now.")
    model = dict(
        coefficients=dict.fromkeys(FEATURES, 0),
        threshold_low=0.3,
        threshold_high=0.65,
        status="research_comparison",
        intercept=0,
    )
    settings = dict(
        versions=r["versions"],
        baseline_sha256=hashlib.sha256(DEFAULT_MODEL.read_bytes()).hexdigest(),
        comparison=model,
        manifest_sha256="test",
    )
    report = tmp_path / "report.json"
    report.write_text(json.dumps(settings))
    assert research_prediction(r, report, DEFAULT_MODEL)["band"] == "medium"
    r["versions"]["rules"] = "0"
    assert research_prediction(r, report, DEFAULT_MODEL) is None


def test_warning_notice():
    result = submit(url="samagra.shikshaabhiyan.co.in")
    assert result["risk_score"] is None
    assert result["evidence"][0]["code"] == "historical_warning"
    assert any("pib.gov.in" in (c["source_url"] or "") for c in result["checks"])


def test_request_model():
    if not Path("artifacts/fusion/text-stack.json").is_file():
        pytest.skip("Combined model export absent")
    result = client.post(
        "/api/analyze", data={"model": "stack", "text": "Software Engineer"}
    ).json()
    assert result["text_model_used"] == "stack"
    assert result["score_kind"] == "heuristic"
    assert (
        client.post(
            "/api/analyze", data={"text": "abc", "model": "invalid"}
        ).status_code
        == 422
    )
