import json

import pytest
from fastapi.testclient import TestClient

from backend.main import app
from ml.distilbert import score_export


def test_optional_model_falls_back(monkeypatch, tmp_path):
    monkeypatch.setenv("TEXT_MODEL", "distilbert")
    monkeypatch.setenv("DISTILBERT_MODEL_PATH", str(tmp_path / "absent"))
    monkeypatch.setattr("ml.inference.score_text", lambda *_: (.25, False))
    body = TestClient(app).post("/api/analyze", data={"text": "Engineering role"}).json()
    assert body["text_model_used"] == "baseline"
    assert body["text_fraud_score"] == .25
    assert body["risk_score"] == 10
    assert "fallback" in body["checks"][0]["observed_value"]


def test_no_model_does_not_claim_attribution(monkeypatch, tmp_path):
    monkeypatch.setenv("TEXT_MODEL", "distilbert")
    monkeypatch.setenv("DISTILBERT_MODEL_PATH", str(tmp_path / "absent"))
    monkeypatch.setenv("BASELINE_MODEL_PATH", str(tmp_path / "missing"))
    body = TestClient(app).post("/api/analyze", data={"text": "Pay a registration fee."}).json()
    assert body["text_model_used"] is body["text_fraud_score"] is None
    assert body["risk_score"] == 35


def test_trusted_local_export(monkeypatch, tmp_path):
    torch = pytest.importorskip("torch")
    pytest.importorskip("transformers")
    from transformers import DistilBertConfig, DistilBertForSequenceClassification, DistilBertTokenizerFast

    torch.manual_seed(43)
    vocab = tmp_path / "vocab.txt"
    vocab.write_text("[PAD]\n[UNK]\n[CLS]\n[SEP]\n[MASK]\nengineering\nvacancy\n")
    tokenizer = DistilBertTokenizerFast(vocab_file=str(vocab))
    tokenizer.save_pretrained(tmp_path)
    config = DistilBertConfig(vocab_size=len(tokenizer), dim=16, hidden_dim=32, n_heads=2, n_layers=1,
                              id2label={0: "genuine", 1: "fraudulent"}, label2id={"genuine": 0, "fraudulent": 1})
    model = DistilBertForSequenceClassification(config).eval()
    model.save_pretrained(tmp_path)
    (tmp_path / "screening.json").write_text(json.dumps({"threshold": .6, "max_length": 8}))
    text = "engineering vacancy " * 20
    with torch.inference_mode():
        expected = model(**tokenizer(text, max_length=8, truncation=True, return_tensors="pt")).logits.softmax(-1)[0, 1].item()
    score, flagged = score_export(text, tmp_path)
    assert score == pytest.approx(expected)
    assert flagged == (expected >= .6)
    monkeypatch.setenv("TEXT_MODEL", "distilbert")
    monkeypatch.setenv("DISTILBERT_MODEL_PATH", str(tmp_path))
    body = TestClient(app).post("/api/analyze", data={"text": text}).json()
    assert body["text_model_used"] == "distilbert"
    assert body["text_fraud_score"] == pytest.approx(expected)

    # A broken export may raise a native safetensors exception outside ValueError.
    from ml.distilbert import load_export
    load_export.cache_clear()
    (tmp_path / "model.safetensors").write_bytes(b"broken")
    monkeypatch.setattr("ml.inference.score_text", lambda *_: (.15, False))
    fallback = TestClient(app).post("/api/analyze", data={"text": text}).json()
    assert fallback["text_model_used"] == "baseline"
