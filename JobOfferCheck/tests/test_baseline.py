import csv

from fastapi.testclient import TestClient

from backend.main import app
from ml.train_baseline import train


def test_training_export_and_api_scoring(tmp_path, monkeypatch):
    dataset = tmp_path / "ads.csv"
    with dataset.open("w", newline="") as stream:
        writer = csv.writer(stream)
        writer.writerow(["job_id", "description", "fraudulent"])
        for i in range(60):
            label = i % 2
            message = "pay a registration fee" if label else "engineering team vacancy"
            text = f"{message} role{i}"
            writer.writerow([2 * i, text, label])
            writer.writerow([2 * i + 1, text.upper() + "!", label])

    output = tmp_path / "baseline"
    train(dataset, output)
    with (output / "splits.csv").open() as stream:
        manifest = list(csv.DictReader(stream))
    assert {int(row["job_id"]) for row in manifest} == set(range(120))
    assert {row["split"] for row in manifest} == {"train", "validation", "test"}
    assert len({(row["group_hash"], row["split"]) for row in manifest}) == 60

    monkeypatch.setenv("BASELINE_MODEL_PATH", str(output / "model.joblib"))
    client = TestClient(app)
    for text, flagged in [("pay a registration fee", True), ("engineering team vacancy", False)]:
        response = client.post("/api/analyze", files={"text": (None, text)})
        assert response.status_code == 200
        body = response.json()
        assert body["score_kind"] == "heuristic"
        assert body["analysis_status"] == "partial"
        assert 0 <= body["text_fraud_score"] <= 1
        check = next(item for item in body["checks"] if item["code"] == "text_analysis")
        assert check["status"] == "scored"
        assert ("exceeds or meets" in check["detail"]) == flagged

    unknown = client.post("/api/analyze", data={"text": "xyzzy"}).json()
    assert unknown["risk_score"] is None
    assert unknown["analysis_status"] == "unavailable"
