import re
import unicodedata
from functools import lru_cache
from pathlib import Path

import joblib

DEFAULT_MODEL = Path(__file__).resolve().parents[1] / "artifacts/baseline/model.joblib"


def normalize(text):
    return " ".join(re.findall(r"\w+", unicodedata.normalize("NFKC", text).casefold()))


@lru_cache(maxsize=1)
def load_model(path, modified):
    return joblib.load(path)


def score_text(text, path):
    if not path.is_file() or not normalize(text):
        return None
    bundle = load_model(path, path.stat().st_mtime_ns)
    features = bundle["vectorizer"].transform([text])
    if not features.nnz:
        return None
    score = float(bundle["classifier"].predict_proba(features)[0, 1])
    return score, score >= bundle["threshold"]
