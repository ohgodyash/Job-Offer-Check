"""Load an immutable, locally exported fraud classifier on CPU."""
import json
import math
from functools import lru_cache
from pathlib import Path

DEFAULT_EXPORT = Path(__file__).resolve().parents[1] / "artifacts/distilbert"


@lru_cache(maxsize=1)
def load_export(path, modified):
    from transformers import DistilBertForSequenceClassification, DistilBertTokenizerFast

    meta = json.loads((path / "screening.json").read_text())
    threshold, length = meta["threshold"], meta["max_length"]
    if not 0 <= threshold <= 1 or not isinstance(length, int) or not 2 <= length <= 512:
        raise ValueError("Invalid screening settings")
    model, loading = DistilBertForSequenceClassification.from_pretrained(
        path, local_files_only=True, use_safetensors=True, output_loading_info=True)
    if any(loading[key] for key in ("missing_keys", "mismatched_keys", "unexpected_keys", "error_msgs")):
        raise ValueError("Incomplete or incompatible classifier weights")
    if model.config.id2label != {0: "genuine", 1: "fraudulent"}:
        raise ValueError("Unexpected classifier labels")
    tokenizer = DistilBertTokenizerFast.from_pretrained(path, local_files_only=True)
    return tokenizer, model.cpu().eval(), length, threshold


def score_export(text, path):
    import torch

    tokenizer, model, length, threshold = load_export(path, (path / "screening.json").stat().st_mtime_ns)
    inputs = tokenizer(text, truncation=True, max_length=length, return_tensors="pt")
    with torch.inference_mode():
        score = model(**inputs).logits.softmax(-1)[0, 1].item()
    if not math.isfinite(score):
        raise ValueError("Invalid model output")
    return score, score >= threshold
