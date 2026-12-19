"""Opt-in browser tests against the local packaged app."""

import os
from pathlib import Path

import pytest

DEMO_URL = os.getenv("DEMO_URL", "http://127.0.0.1:8000")


@pytest.mark.skipif(
    os.getenv("RUN_DEMO_BROWSER") != "1",
    reason="requires a running local demo and Chromium",
)
@pytest.mark.parametrize("width", [390, 1280])
def test_multimodal_demo(width):
    from playwright.sync_api import sync_playwright, expect

    with sync_playwright() as playwright:
        browser = playwright.chromium.launch()
        try:
            page = browser.new_page(viewport={"width": width, "height": 844})
            page.goto(DEMO_URL)
            expect(page.locator(".plasma canvas")).to_have_count(1)
            expect(
                page.get_by_role("button", name="Check offer", exact=True)
            ).to_be_in_viewport()
            assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
            page.get_by_label("Offer or message").fill(
                "Company: Anthropic\nOfficial domain: example.com\nAct now!"
            )
            image = Path(__file__).resolve().parents[1] / "docs/phase-3/fee-request.png"
            upload = page.locator('input[type="file"]')
            upload.set_input_files(image)
            upload.set_input_files(
                {"name": "bad.txt", "mimeType": "text/plain", "buffer": b"invalid"}
            )
            expect(page.get_by_role("alert")).to_contain_text(
                "No screenshot is attached"
            )
            expect(page.get_by_text(image.name, exact=True)).to_have_count(0)
            upload.set_input_files(image)
            page.get_by_label("Application or company URL").fill(
                "https://example.com/jobs"
            )
            if width < 820:
                page.get_by_label("Load an example").select_option(
                    label="Published listing"
                )
            else:
                page.get_by_role("button", name="Published listing").click()
            page.get_by_role("button", name="Restore draft").click()
            expect(page.get_by_text(image.name, exact=True)).to_be_visible()
            expect(page.get_by_label("Application or company URL")).to_have_value(
                "https://example.com/jobs"
            )
            page.get_by_role("button", name="Check offer", exact=True).click()
            result = page.get_by_role("region", name="Assessment")
            expect(
                result.get_by_role("heading", name="Payment requested")
            ).to_be_visible(timeout=20000)
            expect(
                result.get_by_text("Do not transfer money.", exact=False)
            ).to_be_in_viewport()
            expect(result.locator(".lead")).to_contain_text(
                "Pay a registration fee of INR 500."
            )
            expect(result.locator(".lead")).to_contain_text("Screenshot")
            result.get_by_text("Score breakdown", exact=True).click()
            expect(result.locator(".riskEstimate")).to_contain_text("High risk")
            expect(result.locator(".riskEstimate")).to_contain_text(
                "Estimated fraud probability"
            )
            expect(result.locator(".riskEstimate")).to_contain_text(
                "balanced study sample"
            )
            result.get_by_text("Verification details and sources").click()
            expect(result.get_by_text("Unavailable", exact=True).first).to_be_visible()
            result.get_by_role("button", name="Edit offer").click()
            expect(page.get_by_label("Application or company URL")).to_have_value(
                "https://example.com/jobs"
            )
            expect(page.get_by_text(image.name, exact=True)).to_be_visible()
            page.get_by_label("Offer or message").press("Control+Enter")
            expect(result).to_be_visible(timeout=20000)
            result.get_by_role("button", name="New check").click()
            expect(page.get_by_label("Offer or message")).to_have_value("")
            expect(page.get_by_label("Application or company URL")).to_have_value("")
            expect(page.get_by_text("Add screenshot", exact=True)).to_be_visible()
        finally:
            browser.close()


@pytest.mark.skipif(
    os.getenv("RUN_DEMO_HTTP") != "1", reason="requires the local demo server"
)
def test_live_multipart_assessment():
    import httpx

    image = Path(__file__).resolve().parents[1] / "docs/phase-3/fee-request.png"
    with httpx.Client(base_url=DEMO_URL, trust_env=False, timeout=20) as client:
        assert client.get("/health").json() == {"status": "ok"}
        assert 'id="root"' in client.get("/").text
        response = client.post(
            "/api/analyze",
            data={
                "text": "Company: Anthropic\nOfficial domain: example.com\nAct now!",
                "url": "https://example.com/jobs",
            },
            files={"screenshot": (image.name, image.read_bytes(), "image/png")},
        )
    response.raise_for_status()
    result = response.json()
    assert result["risk_band"] == "high" and result["score_kind"] == "learned_fusion"
    assert (
        result["fusion"]["status"] == "reviewed"
        and result["fusion"]["protocol"] == "grouped"
    )
    assert result["fraud_probability"] == result["fusion"]["estimate"]
    assert result["risk_score"] == round(100 * result["fraud_probability"])
    assert "internal study" in result["score_notice"]
    assert result["fusion"]["thresholds"][1] <= result["fraud_probability"] <= 1
    assert any(
        e["source"] == "screenshot" and e["code"] == "upfront_fee"
        for e in result["evidence"]
    )
    assert any(c["status"] == "unavailable" for c in result["checks"])
