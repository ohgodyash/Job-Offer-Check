import json
from pathlib import Path

from fastapi.testclient import TestClient
import httpx
import pytest

from backend import verification
from backend.main import app


@pytest.fixture(autouse=True)
def offline(monkeypatch):
    registry = json.loads((Path(__file__).parent / "fixtures/companies.json").read_text())
    monkeypatch.setattr(verification, "REGISTRY", registry)
    monkeypatch.delenv("VERIFY_RDAP", raising=False)
    monkeypatch.delenv("VERIFY_JOB_BOARDS", raising=False)
    def no_network(endpoint):
        pytest.fail(f"Unexpected outbound lookup to {endpoint}")
    monkeypatch.setattr(verification, "fetch_json", no_network)


def analyze(text="", url=""):
    response = TestClient(app).post("/api/analyze", data={"text": text, "url": url})
    assert response.status_code == 200
    body = response.json()
    return {c["code"]: c for c in body["checks"]}, body


@pytest.mark.parametrize("text,url,status", [
    ("", "www.juniper-example.co.uk/jobs", "matched"),
    ("", "juniper-example.co.uk", "matched"),
    ("Company: Juniper Example Ltd", "https://jobs.juniper-example.co.uk/apply", "matched"),
    ("", "https://job-boards.greenhouse.io/juniper-example/jobs/42", "matched"),
    ("Company: Juniper Example", "https://job-boards.greenhouse.io/elsewhere/jobs/42", "unverified"),
    ("Company: Juniper Example", "https://job-boards.greenhouse.io/juniper-example/../another", "unverified"),
    ("Company: Juniper Example", "https://agency.example.com/jobs", "unverified"),
    ("Company: Unknown Company", "https://juniper-example.co.uk", "unverified"),
    ("Company: Juniper Example", "", "unverified"),
    ("Company: Juniper Example\nOfficial domain: juniper-example.co.uk.other.co.uk", "", "mismatch"),
    ("Company: Juniper Example\nOfficial domain: http://[", "", "unverified"),
])
def test_domain(text, url, status):
    checks, body = analyze(text, url)
    assert checks["url_verification"]["status"] == status
    assert any(e["code"] == "company_domain_mismatch" for e in body["evidence"]) == (status == "mismatch")


def test_distinct_official_claim_and_application():
    checks, _ = analyze("Company: Juniper Example\nOfficial domain: other.com", "https://juniper-example.co.uk")
    assert checks["official_domain"]["status"] == "mismatch"
    assert checks["url_verification"]["status"] == "matched"


@pytest.mark.parametrize("claim,status", [("Job ID: 42", "matched"), ("Job ID: 99", "unverified"),
    ("Role: Analyst\nLocation: Pune", "matched"), ("Role: Analyst\nLocation: Delhi", "unverified")])
def test_vacancy(monkeypatch, claim, status):
    monkeypatch.setenv("VERIFY_JOB_BOARDS", "1")
    def listing(endpoint):
        assert endpoint == "https://boards-api.greenhouse.io/v1/boards/juniper-example/jobs"
        return {"jobs": [{"id": 42, "title": "Analyst", "location": {"name": "Pune"}}]}
    monkeypatch.setattr(verification, "fetch_json", listing)
    checks, _ = analyze("Company: Juniper Example\n" + claim)
    assert checks["vacancy"]["status"] == status
    if status == "matched":
        assert checks["vacancy"]["observed_value"] == "42 · Analyst · Pune"


def test_provider_timeout(monkeypatch):
    monkeypatch.setenv("VERIFY_JOB_BOARDS", "1")
    def timeout(_):
        raise httpx.ReadTimeout("timeout")
    monkeypatch.setattr(verification, "fetch_json", timeout)
    checks, _ = analyze(url="https://job-boards.greenhouse.io/juniper-example/jobs/42")
    assert checks["url_verification"]["status"] == "matched"
    assert checks["vacancy"]["status"] == "unavailable"


@pytest.mark.parametrize("events,status", [([], "unavailable"), ([{"eventAction": "registration",
    "eventDate": "2015-04-03T00:00:00Z"}], "read")])
def test_rdap(monkeypatch, events, status):
    monkeypatch.setenv("VERIFY_RDAP", "1")
    def registration(endpoint):
        assert endpoint == "https://rdap.verisign.com/com/v1/domain/example.com"
        return {"ldhName": "EXAMPLE.COM", "events": events}
    monkeypatch.setattr(verification, "fetch_json", registration)
    checks, _ = analyze("Recruiter: Mira Rao", "https://apply.example.com/jobs?private=123")
    assert checks["rdap"]["status"] == status
    assert checks["recruiter"]["status"] == "unverified"
    if events:
        assert checks["rdap"]["observed_value"] == "2015-04-03"


def test_email_domain_and_recruiter_are_separate():
    checks, _ = analyze("Company: Juniper Example\nContact jobs@juniper-example.co.uk or agent@agency.com")
    assert checks["email_domain_0"]["status"] == "matched"
    assert checks["email_domain_1"]["status"] == "unverified"
    assert checks["recruiter"]["status"] == "unverified"
