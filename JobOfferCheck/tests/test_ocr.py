from io import BytesIO
import os
import subprocess

import pytest
from fastapi.testclient import TestClient
from PIL import Image, ImageDraw, ImageFont

from backend.main import app



def screenshot(text="Pay a registration fee of INR 500."):
    image = Image.new("RGB", (900, 100), "white")
    ImageDraw.Draw(image).text((20, 20), text, font=ImageFont.load_default(size=38), fill="black")
    stream = BytesIO()
    image.save(stream, format="PNG")
    return {"screenshot": ("offer.png", stream.getvalue(), "image/png")}


client = TestClient(app)


def test_screenshot_evidence(monkeypatch):
    message = "Pay a registration fee of INR 500."
    monkeypatch.setattr("backend.main.read_screenshot", lambda _: message)
    for data, sources in [({}, ["screenshot"]), ({"text": "Hello. " + message}, ["text", "screenshot"])]:
        response = client.post("/api/analyze", data=data, files=screenshot())
        assert response.status_code == 200
        body = response.json()
        assert [(e["code"], e["sources"], e["excerpt"]) for e in body["evidence"]] == [
            ("upfront_fee", sources, message)]
        assert body["extracted_entities"]["rupee_amounts"] == ["INR 500"]


@pytest.mark.parametrize("text", ["No registration fee.", "The application fee is waived.",
                                  "You do not have to pay a registration fee.",
                                  "Please confirm your availability by Friday."])
def test_no_indicator(text):
    assert client.post("/api/analyze", data={"text": text}).json()["evidence"] == []


def test_entities_and_indicators():
    text = ("Company: Example Labs\nRecruiter: Asha Rao\nMessage us on WhatsApp at +91 98765 43210. "
            "Contact jobs@example.test. Pay immediately or lose your slot.")
    body = client.post("/api/analyze", data={"text": text}).json()
    assert {e["code"] for e in body["evidence"]} == {"urgency", "off_platform_contact"}
    assert body["extracted_entities"] == dict(company_names=["Example Labs"], recruiter_names=["Asha Rao"],
        phone_numbers=["+91 98765 43210"], emails=["jobs@example.test"], domains=["example.test"])


def test_timeout_preserves_other_inputs(monkeypatch):
    def timeout(*args, **kwargs):
        raise subprocess.TimeoutExpired(args[0], kwargs["timeout"])
    monkeypatch.setattr("backend.ocr.subprocess.run", timeout)
    for data in [{}, {"text": "Pay a training fee."}]:
        body = client.post("/api/analyze", data=data, files=screenshot()).json()
        check = next(c for c in body["checks"] if c["code"] == "screenshot_ocr")
        assert check["status"] == "unavailable" and "timed out" in check["detail"]
        if data:
            assert body["evidence"][0]["sources"] == ["text"]
        else:
            assert body["risk_score"] is None and body["analysis_status"] == "unavailable"


@pytest.mark.skipif(os.getenv("RUN_TESSERACT_SMOKE") != "1", reason="opt-in local OCR smoke test")
def test_live_tesseract():
    response = client.post("/api/analyze", files=screenshot())
    assert response.status_code == 200
    body = response.json()
    item, = body["evidence"]
    assert item["code"] == "upfront_fee" and item["source"] == "screenshot"
    assert "registration fee" in item["excerpt"].lower()
    assert body["extracted_entities"]["rupee_amounts"] == ["INR 500"]


def test_fee_waiver_does_not_hide_separate_demand():
    message = "No registration fee, but pay the processing fee of Rs. 500."
    result = client.post("/api/analyze", data={"text": message}).json()
    assert [item["code"] for item in result["evidence"]] == ["upfront_fee"]
    assert result["extracted_entities"]["rupee_amounts"] == ["Rs. 500"]


def test_rejects_long_image_before_ocr():
    stream = BytesIO()
    Image.new("L", (12001, 1)).save(stream, format="PNG")
    response = client.post("/api/analyze", files={"screenshot": ("long.png", stream.getvalue(), "image/png")})
    assert response.status_code == 413
