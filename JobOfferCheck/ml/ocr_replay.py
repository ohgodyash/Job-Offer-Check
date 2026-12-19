"""Render normalized claims as machine-generated test images. Never add them to genuine image counts."""

import json
from unittest.mock import patch
from fastapi.testclient import TestClient
from backend.main import app
from ml.lab import render
from ml.study import MANIFEST, OUTPUT, read
from ml.evidence import digest


def run():
    results = []
    with (
        patch.dict(
            "os.environ",
            dict(
                EVIDENCE_MODEL=str(OUTPUT / "lab.json"),
                VERIFY_RDAP="0",
                VERIFY_COMPANIES="0",
                VERIFY_JOB_BOARDS="0",
                ADMIN_TOKEN="",
                REVIEWED_FUSION_SHA256="",
            ),
        ),
        TestClient(app) as client,
    ):
        for row in read(MANIFEST):
            if row.representation != "normalized_claim":
                raise ValueError("Only normalized claims may be rendered")
            img = render(row.text)
            res = client.post(
                "/api/analyze",
                data={"text": row.text, "url": row.url, "model": "distilbert"},
                files={"screenshot": ("generated.png", img, "image/png")},
            )
            res.raise_for_status()
            body = res.json()
            if not body["fusion"] or body["fusion"]["status"] != "research_only":
                raise ValueError("Unexpected scoring path")
            results.append(
                dict(
                    case_id=row.case_id,
                    generated_sha256=digest(img),
                    ocr_read=bool(body["ocr_text"]),
                    ocr_distance=body["fusion"]["inputs"]["ocr_text_conflict"],
                    entity_conflict=body["fusion"]["inputs"]["entity_conflict"],
                )
            )
    stats = dict(
        scope="Generated renderings only, no new cases or labels. Data excluded from fitting and validation.",
        count=len(results),
        readable=sum(i["ocr_read"] for i in results),
        exact_normalized=sum(i["ocr_read"] and i["ocr_distance"] == 0 for i in results),
    )
    print(stats)
    (OUTPUT / "ocr-replay.json").write_text(
        json.dumps(dict(**stats, results=results), indent=2) + "\n"
    )


if __name__ == "__main__":
    run()
