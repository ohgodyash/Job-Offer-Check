from io import BytesIO

import pytest
from fastapi.testclient import TestClient
from PIL import Image

from backend.main import MAX_IMAGE_BYTES, app

client = TestClient(app)


@pytest.fixture(autouse=True)
def missing_model(monkeypatch, tmp_path):
    monkeypatch.setattr("backend.main.read_screenshot", lambda _: "")
    monkeypatch.setenv("BASELINE_MODEL_PATH", str(tmp_path / "missing.joblib"))


def image_bytes(file_format: str) -> bytes:
    buffer = BytesIO()
    Image.new("RGB", (10, 10), "white").save(buffer, format=file_format)
    return buffer.getvalue()


def test_health():
    response = client.get("/health")
    assert response.status_code == 200
    assert response.json() == {"status": "ok"}


@pytest.mark.parametrize("file_format,mime", [("PNG", "image/png"), ("JPEG", "image/jpeg")])
def test_complete_form(file_format, mime):
    message = "Synthetic private recruiter message"
    url = "https://careers.example.com/job"
    response = client.post(
        "/api/analyze",
        data={"text": message, "url": url},
        files={"screenshot": ("offer", image_bytes(file_format), mime)},
    )
    assert response.status_code == 200
    body = response.json()
    assert body["analysis_status"] == "partial"
    assert body["risk_band"] is body["risk_score"] is body["score_kind"] is None
    assert body["evidence"] == []
    assert body["extracted_entities"] == {"domains": ["careers.example.com"]}
    assert {check["code"]: check["status"] for check in body["checks"]} == {
        "text_analysis": "unavailable", "screenshot_ocr": "unavailable", "vacancy": "not_applicable",
        "url_verification": "unverified", "rdap": "unavailable",
    }
    assert message not in response.text
    assert url not in response.text


@pytest.mark.parametrize(
    "data, expected_check",
    [({"url": "https://example.com/job"}, "url_verification"), ({"text": "Apply online"}, "text_analysis")],
)
def test_single_text_or_url(data, expected_check):
    response = client.post(
        "/api/analyze",
        files={field: (None, value) for field, value in data.items()},
    )
    assert response.status_code == 200
    checks = {check["code"]: check["status"] for check in response.json()["checks"]}
    if expected_check == "url_verification":
        assert checks.pop(expected_check) == "unverified"
        assert checks.pop("rdap") == "unavailable"
    else:
        assert checks.pop(expected_check) == "unavailable"
    assert set(checks.values()) == {"not_applicable"}


def test_screenshot_only():
    response = client.post(
        "/api/analyze", files={"screenshot": ("offer.png", image_bytes("PNG"), "image/png")}
    )
    assert response.status_code == 200


@pytest.mark.parametrize(
    "data",
    [
        {},
        {"text": "   ", "url": " "},
        {"text": "x" * 20_001},
        {"url": "jobs@nimbora.example"},
        {"url": "invalid"},
        {"url": "ftp://example.com"},
        {"url": "https:///"},
        {"url": "https://example.com/a b"},
    ],
)
def test_invalid_fields(data):
    response = client.post("/api/analyze", data=data)
    assert response.status_code == 422


@pytest.mark.parametrize("contents", [b"not an image", image_bytes("GIF"), image_bytes("PNG")[:32]])
def test_rejects_invalid_image(contents):
    response = client.post(
        "/api/analyze", files={"screenshot": ("offer.png", contents, "image/png")}
    )
    assert response.status_code == 422


def test_rejects_oversized_upload():
    response = client.post(
        "/api/analyze", files={"screenshot": ("large.png", b"x" * (MAX_IMAGE_BYTES + 1), "image/png")}
    )
    assert response.status_code == 413


@pytest.mark.parametrize(
    "origin, allowed", [("http://127.0.0.1:5173", True), ("https://unknown.example", False)]
)
def test_cors(origin, allowed):
    response = client.options(
        "/api/analyze", headers={"Origin": origin, "Access-Control-Request-Method": "POST"}
    )
    assert (response.headers.get("access-control-allow-origin") == origin) is allowed
