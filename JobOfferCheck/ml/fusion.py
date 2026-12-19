"""Use the exact same evidence vector during research replay and optional inference."""

from pathlib import Path
import hashlib
import json
import math
from scipy.special import expit

FEATURES = [
    "text_score",
    "missing_text_score",
    "fee",
    "urgency",
    "private_contact",
    "domain_match",
    "domain_mismatch",
    "vacancy_match",
    "domain_unknown",
    "vacancy_unknown",
    "ocr_unavailable",
    "both_sources_agree",
    "recruiter_unverified",
    "source_conflict",
    "identity_request",
    "secret_request",
    "no_interview",
    "contact_conflict",
    "salary_context",
]


def vector(body):
    checks = {x["code"]: x["status"] for x in body["checks"]}
    codes = {x["code"] for x in body["evidence"]}
    text = body["text_fraud_score"]
    domains = [checks.get(k) for k in ("url_verification", "official_domain")]
    row = [
        text or 0,
        text is None,
        "upfront_fee" in codes,
        "urgency" in codes,
        "off_platform_contact" in codes,
        "matched" in domains,
        "mismatch" in domains,
        checks.get("vacancy") == "matched",
        not ({"matched", "mismatch"} & set(domains)),
        checks.get("vacancy") != "matched",
        checks.get("screenshot_ocr") == "unavailable",
        any({"text", "screenshot"} <= set(e["sources"]) for e in body["evidence"]),
        checks.get("recruiter") == "unverified",
        *[name in codes for name in FEATURES[13:]],
    ]
    return list(map(float, row))


def research_prediction(body, path, baseline):
    if body["text_model_used"] != "baseline" or body["risk_score"] is None:
        return None
    report = json.loads(Path(path).read_text())
    model = report["comparison"]
    if (
        model["status"] != "research_comparison"
        or report["baseline_sha256"]
        != hashlib.sha256(baseline.read_bytes()).hexdigest()
        or set(model["coefficients"]) != set(FEATURES)
        or report.get("versions") != body["versions"]
    ):
        return None
    lo, hi = model["threshold_low"], model["threshold_high"]
    terms = {
        key: val * model["coefficients"][key]
        for key, val in zip(FEATURES, vector(body), strict=True)
    }
    z = model["intercept"] + sum(terms.values())
    if not math.isfinite(z) or not 0 <= lo < hi <= 1:
        return None
    probability = float(expit(z))
    return dict(
        estimate=probability,
        band="high" if probability >= hi else "medium" if probability >= lo else "low",
        logit_terms=terms,
        manifest=report["manifest_sha256"],
        status="research_only",
    )
