"""Only pinned, compatible models can replace the fallback screening points."""

import json
import math
import os
from pathlib import Path
from scipy.special import expit
from ml.contact import VERSION, signals
from ml.evidence import FIELDS, digest, vector

PILOT = Path(__file__).resolve().parents[1] / "artifacts/study/fusion.json"


GROUPED = PILOT.parents[1] / "grouped/fusion.json"
# Reviewed for the local academic application only. Retraining cannot implicitly
# promote a different model. Never infer approval from an input file's contents.
LOCAL_DIGEST = "7efac3ddd2fd752af7b04dbd984315b7e272bfa012fa705bf6b0dd631e24580a"


def configure_local():
    os.environ.setdefault("TEXT_MODEL", "distilbert")
    if "EVIDENCE_MODEL" not in os.environ:
        os.environ["EVIDENCE_MODEL"] = str(GROUPED)
        os.environ.setdefault("REVIEWED_FUSION_SHA256", LOCAL_DIGEST)


def predict(body, text):
    path = os.getenv("EVIDENCE_MODEL", str(PILOT))
    if (
        not path
        or body["text_model_used"] != "distilbert"
        or body["risk_score"] is None
    ):
        return None
    try:
        payload = Path(path).read_bytes()
        artifact = digest(payload)
        model = json.loads(payload)
        if model["schema"] != 1 or model["versions"] != body["versions"]:
            return None
        if model["status"] not in ("research_only", "candidate_for_review"):
            return None
        coef = model["coefficients"]
        if set(coef) != set(FIELDS):
            return None
        protocol = model.get("protocol", "original")
        if protocol not in {"original", "grouped", "replication"}:
            return None
        if protocol != "original" and model.get("feature_version") != VERSION:
            return None
        features = signals if protocol != "original" else vector
        values = features(body, text, model["reuse"])
        slope = model["calibration"]["slope"]
        offset = model["calibration"]["intercept"] + slope * model["intercept"]
        terms = {
            k: float(slope * coef[k] * v) for k, v in zip(FIELDS, values, strict=True)
        }
        z = offset + sum(terms.values())
        low, high = model["thresholds"]
        if not 0 < low < high < 1 or not math.isfinite(z) or slope <= 0:
            return None
        probability = float(expit(z))
        active = (
            model["status"] == "candidate_for_review"
            and not model["blockers"]
            and set(model["variable_features"]) == set(FIELDS)
            and model["screenshots"] > 0
            and model["synthetic_training_count"] == 0
            and artifact == os.getenv("REVIEWED_FUSION_SHA256")
            and not any(
                c["code"] == "screenshot_ocr" and c["status"] == "unavailable"
                for c in body["checks"]
            )
        )
        return dict(
            status="reviewed" if active else "research_only",
            model=artifact[:16],
            protocol=protocol,
            screenshots=model["screenshots"],
            cases=sum(model["counts"].values()),
            estimate=probability,
            band="high"
            if probability >= high
            else "medium"
            if probability >= low
            else "low",
            thresholds=[low, high],
            inputs=dict(zip(FIELDS, values)),
            logit_terms=terms,
            offset=offset,
            variable_features=model["variable_features"],
            synthetic_training_count=model["synthetic_training_count"],
        )
    except (
        OSError,
        TypeError,
        ValueError,
        AttributeError,
        KeyError,
        OverflowError,
        RecursionError,
    ):
        return None


def apply(response, text):
    if response.text_model_used != "distilbert":
        return
    result = predict(response.model_dump(), text)
    response.fusion = result
    if not result or result["status"] != "reviewed":
        return
    response.versions["fusion"] = result["model"]
    response.risk_score = round(100 * result["estimate"])
    response.risk_band = result["band"]
    response.score_kind = "learned_fusion"
    response.score_components = []
    response.score_notice = "The score reflects an internal study. It cannot confirm fraud or verify a recruiter. Follow any direct warnings regardless of the score."
