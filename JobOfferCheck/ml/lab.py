"""Synthetic OCR fixtures for a separate non-deployable training exercise."""

import json
from pathlib import Path
from io import BytesIO
from unittest.mock import patch
from fastapi.testclient import TestClient
from PIL import Image, ImageFont, ImageDraw
from backend.main import app

EXERCISES = Path(__file__).resolve().parents[1] / "data/study/exercises.json"


def render(text):
    # Construct unit-test inputs locally. These never count as real screenshots.
    font = ImageFont.load_default(size=30)
    width = max(1040, int(max(font.getlength(line) for line in text.splitlines())) + 64)
    image = Image.new("RGB", (width, 80 + 50 * len(text.splitlines())), "white")
    ImageDraw.Draw(image).multiline_text(
        (30, 24), text, font=font, fill="black", spacing=14
    )
    buf = BytesIO()
    image.save(buf, format="PNG")
    return buf.getvalue()


def exercises():
    examples = []
    with (
        patch.dict(
            "os.environ",
            dict(
                EVIDENCE_MODEL="",
                VERIFY_RDAP="0",
                VERIFY_JOB_BOARDS="0",
                FUSION_REPORT="",
                ADMIN_TOKEN="",
            ),
        ),
        TestClient(app) as client,
    ):
        for label, text, picture, url in json.loads(EXERCISES.read_text()):
            image = render(picture)
            response = client.post(
                "/api/analyze",
                data=dict(text=text, url=url, model="distilbert"),
                files={"screenshot": ("exercise.png", image, "image/png")},
            )
            response.raise_for_status()
            body = response.json()
            if not body["ocr_text"] or body["text_model_used"] != "distilbert":
                raise ValueError("Training exercise requires Tesseract and DistilBERT")
            examples.append((text, body, label == "fraudulent"))
    return examples
