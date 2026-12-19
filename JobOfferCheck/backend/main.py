from backend import records, context, reuse, india, policy
from sqlalchemy.exc import SQLAlchemyError
from fastapi.responses import JSONResponse
import hashlib
from pathlib import Path
import os
from backend.indicators import indicators, text_fragments
from backend.verification import verify
from backend.scoring import ScoreComponent, band, score_components
from backend.ocr import OCRUnavailable, read_screenshot
from ml.inference import screen
from ml.predict_study import apply as apply_fusion
from ml.entities import MODEL as ENTITY_MODEL
from io import BytesIO
from os import getenv
from typing import Annotated, Literal

from fastapi import Header, FastAPI, File, Form, HTTPException, UploadFile
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel, HttpUrl, TypeAdapter
from PIL import Image, UnidentifiedImageError

MAX_IMAGE_BYTES = 5 * 1024 * 1024
MAX_IMAGE_PIXELS = 25_000_000
IMAGE_FORMATS = ("PNG", "JPEG")
URL_ADAPTER = TypeAdapter(HttpUrl)

EvidenceSource = Literal[
    "text", "screenshot", "url", "registry", "job_board", "history"
]
CheckStatus = Literal[
    "read",
    "scored",
    "matched",
    "mismatch",
    "unverified",
    "not_applicable",
    "unavailable",
]


class Evidence(BaseModel):
    code: str
    source: EvidenceSource
    sources: list[EvidenceSource]
    excerpt: str | None = None
    observed_value: str | None = None
    explanation: str


class Check(BaseModel):
    code: str
    label: str
    status: CheckStatus
    detail: str
    source_url: str | None = None
    observed_value: str | None = None


class AnalysisResponse(BaseModel):
    analysis_status: Literal["unavailable", "partial", "complete"]
    risk_band: Literal["low", "medium", "high"] | None = None
    risk_score: int | None = None
    score_kind: Literal["text_model", "heuristic", "learned_fusion"] | None = None
    text_model_used: Literal["baseline", "distilbert", "stack"] | None = None
    text_fraud_score: float | None = None
    model_flagged: bool = False
    domain_only: bool = False
    score_components: list[ScoreComponent]
    score_notice: str | None = None
    evidence: list[Evidence]
    extracted_entities: dict[str, list[str]]
    checks: list[Check]
    sources: dict[str, dict[str, list[str]]] = {}
    actions: list[str] = []
    versions: dict[str, str] = {}
    saved_id: str | None = None
    save_error: str | None = None
    ocr_text: str | None = None
    verdict: str = ""
    summary: str = ""
    experimental: dict | None = None
    fusion: dict | None = None
    fraud_probability: float | None = None


app = FastAPI(title="Job Offer Check", version="2.2.0")
app.include_router(records.router)


@app.exception_handler(SQLAlchemyError)
async def store_error(request, exc):
    return JSONResponse(
        {"detail": "The local record store is unavailable."}, status_code=503
    )


@app.middleware("http")
async def privacy(request, call_next):
    res = await call_next(request)
    res.headers["Cache-Control"] = "no-store"
    res.headers["X-Content-Type-Options"] = "nosniff"
    res.headers["Referrer-Policy"] = "no-referrer"
    res.headers["Content-Security-Policy"] = (
        "default-src 'self'; style-src 'self' 'unsafe-inline'; img-src 'self' blob: data:; frame-ancestors 'none'; base-uri 'none'"
    )
    return res


def fingerprint(path):
    if not path.is_file():
        return "unavailable"
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()[:12]


BASE = Path(__file__).resolve().parents[1]
VERSIONS = {
    "rules": records.RULES,
    "entities": fingerprint(ENTITY_MODEL),
    "pipeline": hashlib.sha256(
        "".join(
            fingerprint(BASE / name)
            for name in (
                "backend/main.py",
                "backend/policy.py",
                "backend/scoring.py",
                "ml/evidence.py",
                "data/registry/disposable-domains.txt",
                "ml/entities.py",
                "backend/indicators.py",
                "backend/context.py",
                "backend/verification.py",
                "backend/india.py",
                "backend/reuse.py",
                "data/warnings.json",
                "backend/ocr.py",
                "ml/portable.py",
                "artifacts/distilbert/tokenizer.json",
                "artifacts/distilbert/screening.json",
                "artifacts/distilbert/config.json",
            )
        ).encode()
    ).hexdigest()[:16],
    "registry": hashlib.sha256(
        "".join(
            fingerprint(BASE / "data/registry" / name)
            for name in (
                "companies.json",
                "postings.json",
                "recruiters.json",
                "cin.json",
                "agents.json",
            )
        ).encode()
    ).hexdigest()[:12],
    "baseline": fingerprint(
        Path(
            os.getenv(
                "BASELINE_MODEL_PATH", str(BASE / "artifacts/baseline/model.joblib")
            )
        )
    ),
    "distilbert": fingerprint(
        Path(os.getenv("DISTILBERT_MODEL_PATH", str(BASE / "artifacts/distilbert")))
        / "model.safetensors"
    ),
    "stack": fingerprint(BASE / "artifacts/fusion/text-stack.json"),
}


@app.get("/api/config")
def settings():
    from backend.verification import REGISTRY

    try:
        review_enabled = records.staff_enabled()
        default_model = records.model_setting()
    except (SQLAlchemyError, HTTPException):
        review_enabled = records.legacy_enabled()
        default_model = "baseline"
    return dict(
        default_model=default_model,
        companies=[c["name"] for c in REGISTRY],
        review=review_enabled,
        india_companies=len(india.CIN),
        agencies=len(india.RA),
        live_option=getenv("ALLOW_LIVE_CHECKS") == "1",
        legal_entities=getenv("VERIFY_COMPANIES") == "1",
        boards=getenv("VERIFY_JOB_BOARDS") == "1",
        registration=getenv("VERIFY_RDAP") == "1",
        versions=VERSIONS,
    )


app.add_middleware(
    CORSMiddleware,
    allow_origins=[getenv("FRONTEND_ORIGIN", "http://127.0.0.1:5173")],
    allow_methods=["GET", "POST", "PUT", "DELETE"],
    allow_headers=["X-Device-Key", "X-Staff-Key"],
)


@app.get("/health")
def health() -> dict[str, str]:
    return {"status": "ok"}


def normalize_url(url: str) -> str:
    bare_domain = "://" not in url
    if bare_domain:
        url = "https://" + url
    try:
        if not url.lower().startswith(("http://", "https://")) or any(
            character.isspace() for character in url
        ):
            raise ValueError
        parsed = URL_ADAPTER.validate_python(url)
        if not parsed.host or (bare_domain and "." not in parsed.host):
            raise ValueError
        if parsed.username is not None or "\\" in url:
            raise ValueError
        return url
    except ValueError:
        raise HTTPException(422, "Enter a valid HTTP or HTTPS URL.") from None


def validate_image(image_bytes: bytes) -> None:
    try:
        with Image.open(BytesIO(image_bytes), formats=IMAGE_FORMATS) as image:
            if max(image.size) > 12_000:
                raise HTTPException(
                    413, "The screenshot exceeds 12,000 pixels on one side."
                )
            if image.width * image.height > MAX_IMAGE_PIXELS:
                raise HTTPException(413, "The screenshot exceeds 25 megapixels.")
            image.verify()
        with Image.open(BytesIO(image_bytes), formats=IMAGE_FORMATS) as image:
            image.load()
    except Image.DecompressionBombError as error:
        raise HTTPException(413, "The screenshot exceeds 25 megapixels.") from error
    except (UnidentifiedImageError, OSError, ValueError, SyntaxError) as error:
        raise HTTPException(422, "Upload a readable PNG or JPEG screenshot.") from error


def analysis_check(code: str, label: str, supplied: bool, detail: str) -> Check:
    return Check(
        code=code,
        label=label,
        status="unavailable" if supplied else "not_applicable",
        detail=detail if supplied else "No input supplied for this check.",
    )


@app.post("/api/analyze")
def analyze(
    text: Annotated[str, Form(max_length=20_000)] = "",
    screenshot: Annotated[UploadFile | None, File()] = None,
    url: Annotated[str, Form(max_length=2048)] = "",
    model: Annotated[
        Literal["default", "baseline", "distilbert", "stack"], Form()
    ] = "default",
    save: Annotated[bool, Form()] = False,
    share: Annotated[bool, Form()] = False,
    live: Annotated[bool, Form()] = False,
    x_device_key: str = Header(""),
) -> AnalysisResponse:
    if save:
        records.owner(x_device_key)
    if share and (not save or not settings()["review"]):
        raise HTTPException(
            422, "Shared review requires a saved report and a configured staff key."
        )
    text = text.strip()
    url = url.strip()
    if not (text or screenshot or url):
        raise HTTPException(422, "Add job-offer text, a screenshot, or a URL.")

    if url:
        url = normalize_url(url)
    if screenshot is not None:
        image_bytes = screenshot.file.read(MAX_IMAGE_BYTES + 1)
        if len(image_bytes) > MAX_IMAGE_BYTES:
            raise HTTPException(413, "The screenshot must be 5 MB or smaller.")
        validate_image(image_bytes)

    response = AnalysisResponse(
        analysis_status="unavailable",
        evidence=[],
        score_components=[],
        extracted_entities={},
        checks=[
            analysis_check(
                "text_analysis",
                "Text analysis",
                bool(text),
                "Text received. Scoring is unavailable.",
            ),
            analysis_check(
                "screenshot_ocr",
                "Screenshot analysis",
                screenshot is not None,
                "Image validated. Screenshot analysis is unavailable.",
            ),
        ],
    )

    ocr_text = ""
    if screenshot is not None:
        ocr_check = response.checks[1]
        try:
            ocr_text = read_screenshot(image_bytes)
        except OCRUnavailable as error:
            ocr_check.detail = str(error)
        else:
            if ocr_text:
                ocr_check.status = "read"
                ocr_check.detail = "Read screenshot text with local English OCR."
                response.analysis_status = "partial"
            else:
                ocr_check.detail = "No readable text found in the screenshot."

    fragments = text_fragments(text, ocr_text)
    combined = "\n".join(excerpt for excerpt, _ in fragments)
    response.sources = context.details(text, ocr_text, url)
    response.ocr_text = ocr_text or None
    for group in response.sources.values():
        for kind, values in group.items():
            target = response.extracted_entities.setdefault(kind, [])
            target.extend(value for value in values if value not in target)
    for code, sources, excerpt, description in context.context(
        response.sources, text, ocr_text, url
    ):
        response.evidence.append(
            Evidence(
                code=code,
                source=sources[0],
                sources=sources,
                excerpt=excerpt,
                explanation=description,
            )
        )
    for excerpt, sources in fragments:
        for code, explanation in indicators(excerpt):
            response.evidence.append(
                Evidence(
                    code=code,
                    source=sources[0],
                    sources=sources,
                    excerpt=excerpt,
                    explanation=explanation,
                )
            )
    if response.evidence or response.extracted_entities:
        response.analysis_status = "partial"
    if combined:
        response.checks[0] = analysis_check(
            "text_analysis", "Text analysis", True, "Text screening score unavailable."
        )
    try:
        default_model, rules, revision = policy.runtime()
    except SQLAlchemyError:
        default_model, rules, revision = "baseline", policy.stock(), None
    requested = default_model if model == "default" else model
    assessable = context.assessable(combined, response)
    if combined and not assessable:
        response.checks[
            0
        ].detail = (
            "Too little job information. Include the role and the original message."
        )
    result = screen(combined, requested) if combined and assessable else None
    if result is not None:
        score, flagged, response.text_model_used = result
        response.text_fraud_score = score
        response.model_flagged = bool(flagged)
        response.analysis_status = "partial"
        response.checks[0].status = "scored"
        label = {
            "distilbert": "DistilBERT",
            "baseline": "TF-IDF logistic regression",
            "stack": "TF-IDF + DistilBERT stacked model",
        }[response.text_model_used]
        response.checks[0].observed_value = label + (
            " (baseline fallback)"
            if requested != response.text_model_used
            and response.text_model_used == "baseline"
            else ""
        )
        response.checks[0].detail = (
            "Text exceeds or meets the fraud screening threshold."
            if flagged
            else "Text falls below the fraud screening threshold."
        )
    verification = [
        Check(**item)
        for item in verify(
            combined,
            url,
            response.extracted_entities,
            live and getenv("ALLOW_LIVE_CHECKS") == "1",
        )
    ]
    response.checks.extend(verification)
    conflict = context.email_conflict(
        verification, response.extracted_entities, combined
    )
    if conflict:
        email, description = conflict
        sources = [
            key
            for key, details in response.sources.items()
            if any(
                x.casefold().endswith("@" + email) for x in details.get("emails", [])
            )
        ]
        response.evidence.append(
            Evidence(
                code="contact_conflict",
                source="registry",
                sources=sources + ["registry"],
                observed_value=email,
                explanation=description,
            )
        )
    for host in set(response.extracted_entities.get("domains", [])):
        if host.lower().rstrip(".") in {
            "www.sarvashiksha.online",
            "samagra.shikshaabhiyan.co.in",
            "shikshaabhiyan.org.in",
        }:
            notice = "India’s Ministry of Education named this host in a March 2022 recruitment warning. Its current ownership is unknown."
            response.checks.append(
                Check(
                    code="historical_warning",
                    label="Historical warning",
                    detail=notice,
                    status="read",
                    observed_value=host,
                    source_url="https://www.pib.gov.in/Pressreleaseshare.aspx?PRID=1803647",
                )
            )
            sources = [
                key
                for key, fields in response.sources.items()
                if host in fields.get("domains", [])
            ]
            response.evidence.append(
                Evidence(
                    code="historical_warning",
                    source="registry",
                    sources=sources + ["registry"],
                    explanation=notice,
                    observed_value=host,
                )
            )
            break
    for code, value, detail in reuse.infrastructure(
        response.extracted_entities, verification
    ):
        response.evidence.append(
            Evidence(
                code=code,
                source="registry",
                sources=["registry"],
                observed_value=value,
                explanation=detail,
            )
        )
    fingerprints = {}
    if save:
        fingerprints = reuse.signature(
            x_device_key,
            text or ocr_text,
            image_bytes if screenshot is not None else None,
            response.extracted_entities,
        )
        try:
            previous = records.recent_signatures(x_device_key)
            hits = reuse.compare(fingerprints, previous)
            for kind, code in [
                ("ad", "duplicate_ad"),
                ("image", "duplicate_screenshot"),
            ]:
                if "same_" + kind in hits or "similar_" + kind in hits:
                    match = "An identical" if "same_" + kind in hits else "A similar"
                    label = "advertisement" if kind == "ad" else "screenshot"
                    response.checks.append(
                        Check(
                            code=code,
                            label="Repeated " + label,
                            status="read",
                            detail=f"{match} {label} appeared in this device’s saved reports. Repetition alone does not indicate fraud.",
                        )
                    )
            reused = [
                f.replace("_", " ")
                for f in ["emails", "phone_numbers", "domains"]
                if f in hits
            ]
            if reused:
                response.evidence.append(
                    Evidence(
                        code="reused_contact",
                        source="history",
                        sources=["history"],
                        observed_value=", ".join(reused),
                        explanation="This device has a saved report for another employer with the same contact or domain. A staffing agency could explain this.",
                    )
                )
        except (SQLAlchemyError, OSError):
            response.checks.append(
                Check(
                    code="history",
                    label="History comparison",
                    status="unavailable",
                    detail="Could not compare saved reports.",
                )
            )
    if len(response.evidence) > 100:
        first = {item.code: item for item in reversed(response.evidence)}
        response.evidence = list(first.values()) + [
            e for e in response.evidence[:70] if e not in first.values()
        ]
    for item in verification:
        if item.status == "mismatch":
            response.evidence.append(
                Evidence(
                    code="company_domain_mismatch"
                    if item.code in {"url_verification", "official_domain"}
                    else "record_conflict",
                    source="registry",
                    sources=["registry"],
                    observed_value=item.observed_value,
                    explanation=item.detail,
                )
            )
    policy.filter_evidence(response, rules, text, ocr_text, Evidence)
    response.evidence.sort(
        key=lambda item: context.PRIORITY.get(item.code, len(context.PRIORITY))
    )
    if any(item.status in {"matched", "mismatch", "read"} for item in verification):
        response.analysis_status = "partial"
    domain_checks = [
        c for c in verification if c.code in {"url_verification", "official_domain"}
    ]
    domain_checked = any(c.status in {"matched", "mismatch"} for c in domain_checks)
    response.score_components = score_components(
        response.text_fraud_score,
        response.evidence,
        bool(combined) and assessable,
        domain_checked,
    )
    policy.weight(response, rules)
    # A resolved domain comparison supplies an observed zero or a mismatch penalty.
    points = [
        component.points
        for component in response.score_components
        if component.points is not None
    ]
    # Preserve the historical URL-only API contract, but never score an empty
    # message, an unreadable attachment or a greeting based on the domain alone.
    response.domain_only = (
        domain_checked
        and not any(points)
        and not response.evidence
        and response.text_fraud_score is None
    )
    if (
        response.text_fraud_score is not None
        or (response.domain_only and not text and screenshot is None)
        or any(points)
    ):
        response.risk_score = min(100, sum(points))
        response.risk_band = band(response.risk_score)
        response.score_kind = "heuristic"
        response.analysis_status = "partial"
        corroborated = (
            all(c.status == "matched" for c in domain_checks)
            and any(c.code == "vacancy" and c.status == "matched" for c in verification)
            and any(
                c.code == "recruiter" and c.status == "matched" for c in verification
            )
        )
        response.score_notice = (
            "Provisional score"
            if corroborated
            else "Provisional score, limited evidence"
        )
    response.versions = {
        name: value
        for name, value in VERSIONS.items()
        if name
        in {"rules", "registry", "entities", "pipeline", response.text_model_used}
        or response.text_model_used == "stack"
    }
    response.versions["rules"] = policy.rule_version(rules, revision)
    if getenv("FUSION_REPORT") and assessable:
        from ml.fusion import research_prediction

        try:
            response.experimental = research_prediction(
                response.model_dump(),
                getenv("FUSION_REPORT"),
                Path(
                    getenv(
                        "BASELINE_MODEL_PATH",
                        str(BASE / "artifacts/baseline/model.joblib"),
                    )
                ),
            )
        except (OSError, ValueError, TypeError, KeyError, OverflowError):
            response.experimental = None
    if (
        Path(
            os.getenv("DISTILBERT_MODEL_PATH", str(BASE / "artifacts/distilbert"))
        ).resolve()
        == (BASE / "artifacts/distilbert").resolve()
    ):
        apply_fusion(response, text)
    if (
        response.score_kind == "learned_fusion"
        and response.fusion
        and response.fusion["status"] == "reviewed"
        and response.fusion["protocol"] == "grouped"
        and not response.domain_only
    ):
        response.fraud_probability = response.fusion["estimate"]
    response.actions = context.actions(response)
    if any(e.code.startswith("custom_") for e in response.evidence):
        response.actions.append(
            "Confirm the flagged wording with an independent employer contact."
        )
    response.verdict, response.summary = context.verdict(response)
    if save:
        try:
            response.saved_id = records.save(
                response, x_device_key, share, fingerprints
            )
        except (SQLAlchemyError, OSError):
            response.save_error = (
                "The assessment succeeded, but the summary could not be saved."
            )
    return response
