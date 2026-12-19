"""Regression tests with isolated storage, simulated services and no outbound requests."""

from datetime import date, timedelta
from pathlib import Path
from io import BytesIO
import hashlib

from fastapi.testclient import TestClient
import pytest
from PIL import Image

from backend import india, verification as v, reuse
from backend.main import app

CLIENT = TestClient(app)
PIC = Path("data/phase7/flyer.png").read_bytes()


@pytest.fixture(autouse=True)
def isolated(tmp_path, monkeypatch):
    for key in (
        "VERIFY_RDAP",
        "VERIFY_COMPANIES",
        "VERIFY_JOB_BOARDS",
        "ALLOW_LIVE_CHECKS",
        "ADMIN_TOKEN",
        "REVIEWER_TOKEN",
        "EVIDENCE_MODEL",
    ):
        monkeypatch.setenv(key, "")
    monkeypatch.setenv("DATABASE_URL", "sqlite:///" + str(tmp_path / "db.sqlite"))
    monkeypatch.setattr("backend.main.screen", lambda *_: (0.1, False, "baseline"))
    monkeypatch.setattr(v, "fetch_json", lambda *_: pytest.fail("Outbound call"))
    monkeypatch.setattr("backend.main.read_screenshot", lambda _: "")


def submit(text, url="", token="", image=None, live=False):
    result = CLIENT.post(
        "/api/analyze",
        data=dict(text=text, url=url, save=bool(token), live=live),
        headers={"X-Device-Key": token},
        files={"screenshot": ("test.png", image, "image/png")} if image else None,
    )
    assert result.status_code == 200, result.text
    body = result.json()
    return body, {c["code"]: c for c in body["checks"]}


def test_registration():
    assert len(india.CIN) > 7400 and len(india.RA) > 1200
    for n, c in [
        ("TCS", "L22210MH1995PLC084781"),
        ("Wipro", "L32102KA1945PLC020800"),
        ("Bosch Limited", "L85110KA1951PLC000761"),
    ]:
        _, checks = submit("Company: " + n + "\nCIN: " + c)
        assert checks["company_registration"]["status"] == "matched"
        assert c in checks["company_registration"]["observed_value"]
    b, c = submit("Company: TCS\nCIN: L85110KA1981PLC013115")
    assert c["company_registration"]["status"] == "mismatch"
    assert "record_conflict" in {e["code"] for e in b["evidence"]}
    assert (
        submit("Company: Unknown\nCIN: L85110KA1981PLC013115")[1][
            "company_registration"
        ]["status"]
        == "unverified"
    )
    assert (
        submit("Company: Wipro\nCIN: unknown")[1]["company_registration"]["status"]
        == "unverified"
    )


def test_live_lei(monkeypatch):
    text = "Company: Infosys"
    assert "lei" not in submit(text, live=True)[1]
    monkeypatch.setenv("ALLOW_LIVE_CHECKS", "1")
    entity = dict(
        legalName={"name": "Infosys Limited"},
        registeredAt={"id": "RA000394"},
        registeredAs="L85110KA1981PLC013115",
        status="ACTIVE",
        jurisdiction="IN",
    )

    def get(endpoint):
        assert endpoint.endswith("=L85110KA1981PLC013115")
        return dict(
            meta={"pagination": {"total": 1}},
            data=[
                {"attributes": dict(entity=entity, registration={"status": "ISSUED"})}
            ],
        )

    monkeypatch.setattr(v, "fetch_json", get)
    assert submit(text, live=True)[1]["lei"]["status"] == "matched"
    entity["status"] = "INACTIVE"
    assert submit(text, live=True)[1]["lei"]["status"] == "unverified"


def test_recruiter(monkeypatch):
    row = dict(
        name="Anita Rao",
        company="Wipro",
        source="https://www.wipro.com/careers/",
        email="test@wipro.com",
        valid_until="2099-01-01",
    )
    monkeypatch.setattr(v, "DIRECTORY", [row])
    text = "Company: Wipro\nRecruiter: Anita Rao\ntest@wipro.com"
    assert submit(text)[1]["recruiter"]["status"] == "matched"
    assert submit(text.replace("Anita", "Alia"))[1]["recruiter"]["status"] == "mismatch"
    assert (
        submit(text.replace("wipro.com", "wipro.com.example.org"))[1]["recruiter"][
            "status"
        ]
        == "unverified"
    )
    token = hashlib.sha256(b"RA1234|anita rao|test@wipro.com").hexdigest()
    monkeypatch.setattr(india, "RA", {"RA1234": ("Acme", token, 3)})
    result = submit(text + "\nAgency: Acme\nRA ID: RA1234")[1]
    assert result["agency"]["status"] == result["signatory"]["status"] == "read"
    assert submit("Agency: Other\nRA ID: RA1234")[1]["agency"]["status"] == "mismatch"


@pytest.mark.parametrize(
    "day,outcome",
    [
        ("2008-10-12T00:00:00Z", "read"),
        ("2999-01-01T00:00:00Z", "unavailable"),
        ("not a date", "unavailable"),
    ],
)
def test_in_rdap(monkeypatch, day, outcome):
    def fetch(endpoint):
        assert endpoint == "https://rdap.nixiregistry.in/rdap/domain/india.gov.in"
        return {
            "ldhName": "india.gov.in",
            "events": [dict(eventAction="registration", eventDate=day)],
        }

    monkeypatch.setattr(v, "fetch_json", fetch)
    assert v.registration("careers.india.gov.in", True)["status"] == outcome


def test_provider_safety(monkeypatch):
    ident = "123456789012345"
    url = "https://jobs.smartrecruiters.com/BoschGroup/" + ident + "-title"
    monkeypatch.setenv("VERIFY_JOB_BOARDS", "1")
    assert (
        submit("Company: Bosch\nJob ID: ../../secrets")[1]["vacancy"]["status"]
        == "unverified"
    )
    assert (
        submit("", "https://jobs.smartrecruiters.com/Unknown/" + ident)[1]["vacancy"][
            "status"
        ]
        == "not_applicable"
    )

    def listing(endpoint):
        assert (
            endpoint
            == "https://api.smartrecruiters.com/v1/companies/BoschGroup/postings/"
            + ident
        )
        return dict(
            active=True,
            id=ident,
            location={"city": "Pune"},
            company={"identifier": "BoschGroup"},
            name="Analyst",
        )

    monkeypatch.setattr(v, "fetch_json", listing)
    assert submit("Role: Analyst", url)[1]["vacancy"]["status"] == "matched"
    assert submit("Role: Another", url)[1]["vacancy"]["status"] == "mismatch"
    sample = "77777777-1234-4321-abcd-000000000001"
    link = "https://jobs.lever.co/cred/" + sample
    monkeypatch.setattr(
        v,
        "fetch_json",
        lambda _: dict(
            jobs=[
                dict(
                    id=sample,
                    text="Tester",
                    hostedUrl=link,
                    categories=dict(location="Pune"),
                )
            ]
        ),
    )
    assert submit("Role: Tester", link)[1]["vacancy"]["status"] == "matched"
    assert any(
        e["code"] == "source_conflict"
        for e in submit("Company: Infosys\nJob ID: 45", link)[0]["evidence"]
    )


def test_reuse_and_privacy(monkeypatch):
    msg = "Company: Infosys\nData entry job now available near Pune. Contact jobs@acme-example.com"
    owner = "a" * 64
    headers = {"X-Device-Key": owner}
    first = submit(msg, token=owner, image=PIC)[0]
    assert "duplicate_ad" not in submit(msg, image=PIC)[1]
    assert "duplicate_ad" not in submit(msg, token="b" * 64, image=PIC)[1]
    second, checks = submit(msg, token=owner, image=PIC)
    assert {"duplicate_ad", "duplicate_screenshot"} <= checks.keys()
    other = submit(msg.replace("Infosys", "Wipro"), token=owner)[0]
    assert "reused_contact" in [e["code"] for e in other["evidence"]]
    saved = CLIENT.get("/api/history", headers=headers).text
    assert not any(
        word in saved for word in ["fingerprints", "acme-example", "Pune", "visual"]
    )
    for r in (first, second, other):
        assert (
            CLIENT.delete("/api/history/" + r["saved_id"], headers=headers).status_code
            == 200
        )
    assert "duplicate_ad" not in submit(msg, token=owner, image=PIC)[1]


def test_near_duplicates():
    text = "Engineering position at a local office in Pune. Work with our team to build customer software and support clients in India."
    image = Image.open(BytesIO(PIC)).convert("RGB")
    out = BytesIO()
    image.resize((920, 920)).save(out, "JPEG", quality=90)
    first = reuse.signature("x" * 64, text, PIC, {})
    another = reuse.signature(
        "x" * 64, text.replace("local", "regional"), out.getvalue(), {}
    )
    assert reuse.compare(another, [first]) == {"similar_ad", "similar_image"}


def test_contact_age_and_multi_source(monkeypatch):
    monkeypatch.setattr(
        "backend.main.read_screenshot", lambda _: "Contact a@foo.org or b@foo.org"
    )
    b, _ = submit("Contact one@foo.org or two@foo.org", image=PIC)
    assert any(e["code"] == "source_conflict" for e in b["evidence"])
    monkeypatch.setenv("VERIFY_RDAP", "1")
    monkeypatch.setattr(
        v,
        "fetch_json",
        lambda _: dict(
            ldhName="example.com",
            events=[
                dict(
                    eventAction="registration",
                    eventDate=(date.today() - timedelta(days=5)).isoformat()
                    + "T12:00:00Z",
                )
            ],
        ),
    )
    b, _ = submit("Hiring developers. Contact jobs@0-mail.com", "example.com")
    assert {"disposable_email", "recent_domain"} <= {e["code"] for e in b["evidence"]}
    assert b["fraud_probability"] is None
