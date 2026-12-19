"""Post-study sensitivity check. Keep the fitted parameters and test IDs frozen."""

import json
from unittest.mock import patch

from fastapi.testclient import TestClient

from backend.main import app
from ml.study import MANIFEST, OUTPUT, read


def run():
    rows = {r.case_id: r for r in read(MANIFEST)}
    model = json.loads((OUTPUT / "fusion.json").read_text())
    results = []
    with (
        patch.dict(
            "os.environ",
            dict(
                EVIDENCE_MODEL=str(OUTPUT / "fusion.json"),
                VERIFY_JOB_BOARDS="0",
                VERIFY_RDAP="0",
                ADMIN_TOKEN="",
            ),
        ),
        TestClient(app) as client,
    ):
        for record in model["test_predictions"]:
            row = rows[record["case_id"]]
            if not row.url:
                continue
            result = client.post(
                "/api/analyze", data=dict(text=row.text, model="distilbert")
            )
            result.raise_for_status()
            f = result.json()["fusion"]
            results.append(
                dict(
                    case_id=row.case_id,
                    original_band=record["band"],
                    without_link=f["band"],
                    delta=f["estimate"] - record["probability"],
                )
            )
    summary = dict(
        paired=len(results),
        band_changes=sum(r["original_band"] != r["without_link"] for r in results),
        max_absolute_delta=max(abs(r["delta"]) for r in results),
    )
    print(summary)
    (OUTPUT / "link-audit.json").write_text(
        json.dumps(dict(**summary, results=results), indent=2) + "\n"
    )


if __name__ == "__main__":
    run()
