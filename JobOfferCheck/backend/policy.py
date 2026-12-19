"""Versioned rule settings and approved, installed model releases."""

from functools import lru_cache
import hashlib
import json
import os
from pathlib import Path
import re

from fastapi import HTTPException
from sqlalchemy import select, insert, update

from backend.storage import ROOT, RULES, config, revisions, uid, stamp, database
from backend.scoring import EXTRA, ScoreComponent
from backend.context import TITLES

DEFAULTS = {
    "urgency": 10,
    "upfront_fee": 35,
    "company_domain_mismatch": 25,
    **{k: w for k, (_, w) in EXTRA.items()},
}
PROTECTED = {"secret_request", "upfront_fee", "identity_request", "historical_warning"}
MODELS = ("baseline", "distilbert", "stack")


def digest(obj):
    return hashlib.sha256(json.dumps(obj, sort_keys=True).encode()).hexdigest()


@lru_cache(maxsize=30)
def hash_file(path, mtime, size, inode):
    with open(path, "rb") as f:
        return hashlib.file_digest(f, "sha256").hexdigest()


def manifest(name):
    base = Path(
        os.getenv("BASELINE_MODEL_PATH", str(ROOT / "artifacts/baseline/model.joblib"))
    )
    folder = Path(
        os.getenv("DISTILBERT_MODEL_PATH", str(ROOT / "artifacts/distilbert"))
    )
    files = {}
    if name in ("baseline", "stack"):
        files["baseline"] = base
    if name in ("distilbert", "stack"):
        for f in [
            "model.safetensors",
            "config.json",
            "screening.json",
            "tokenizer.json",
        ]:
            files[f] = folder / f
    if name == "stack":
        if (
            base != ROOT / "artifacts/baseline/model.joblib"
            or folder != ROOT / "artifacts/distilbert"
        ):
            return None
        files["stack"] = ROOT / "artifacts/fusion/text-stack.json"
    if (
        name == "distilbert"
        and os.getenv("EVIDENCE_MODEL")
        and os.getenv("REVIEWED_FUSION_SHA256")
    ):
        files["fusion"] = Path(os.environ["EVIDENCE_MODEL"])
    hashes = {}
    try:
        for key, path in files.items():
            stat = path.stat()
            hashes[key] = hash_file(
                str(path), stat.st_mtime_ns, stat.st_size, stat.st_ino
            )
    except OSError:
        return None
    if "fusion" in hashes and hashes["fusion"] != os.getenv("REVIEWED_FUSION_SHA256"):
        return None
    return dict(model=name, files=hashes)


def stock():
    return {k: dict(enabled=True, points=DEFAULTS.get(k, 0)) for k in TITLES}


def active(db, kind):
    return (
        db.execute(
            select(revisions)
            .join(config, config.c.value == revisions.c.id)
            .where(config.c.name == kind + "_version", revisions.c.kind == kind)
        )
        .mappings()
        .first()
    )


def snapshot(db):
    model = active(db, "model")
    rules = active(db, "rules")
    name = db.scalar(
        select(config.c.value).where(config.c.name == "model")
    ) or os.getenv("TEXT_MODEL", "baseline")
    if model:
        spec = json.loads(model.payload)
        name = spec["model"]
        if manifest(name) != spec:
            raise HTTPException(
                503,
                "Active model files changed. An administrator must select a verified release.",
            )
    return (
        name,
        json.loads(rules.payload) if rules else stock(),
        rules.id if rules else None,
    )


def runtime():
    if os.getenv("OFFLINE_EVALUATION") == "1":
        return os.getenv("TEXT_MODEL", "baseline"), stock(), None
    with database().connect() as db:
        return snapshot(db)


def publish(db, kind, payload, actor):
    if kind == "model":
        if not payload or manifest(payload["model"]) != payload:
            raise HTTPException(409, "Model version unavailable or its files changed.")
        from ml.inference import screen

        result = screen("Software engineer", payload["model"])
        if not result or result[2] != payload["model"]:
            raise HTTPException(409, "Model failed its local test.")
    old = active(db, kind)
    if not old:
        initial = (
            stock()
            if kind == "rules"
            else manifest(
                db.scalar(select(config.c.value).where(config.c.name == "model"))
                or os.getenv("TEXT_MODEL", "baseline")
            )
        )
        if initial:
            previous = uid()
            db.execute(
                insert(revisions).values(
                    id=previous,
                    kind=kind,
                    created=stamp(),
                    actor="system",
                    payload=json.dumps(initial),
                    digest=digest(initial),
                )
            )
        else:
            previous = None
    else:
        previous = old.id
    rid = uid()
    db.execute(
        insert(revisions).values(
            id=rid,
            kind=kind,
            actor=actor,
            created=stamp(),
            payload=json.dumps(payload),
            digest=digest(payload),
            previous=previous,
        )
    )
    for key, value in [(kind + "_version", rid)] + (
        [("model", payload["model"])] if kind == "model" else []
    ):
        if db.scalar(select(config.c.name).where(config.c.name == key)):
            db.execute(update(config).where(config.c.name == key).values(value=value))
        else:
            db.execute(insert(config).values(name=key, value=value))
    return rid


def version_list(db, kind):
    current = active(db, kind)
    rows = db.execute(
        select(revisions)
        .where(revisions.c.kind == kind)
        .order_by(revisions.c.created.desc())
        .limit(50)
    ).mappings()
    results = []
    for r in rows:
        p = json.loads(r.payload)
        results.append(
            dict(
                id=r.id,
                created=r.created,
                actor=r.actor,
                digest=r.digest,
                current=bool(current and r.id == current.id),
                available=kind == "rules" or manifest(p["model"]) == p,
                description=p.get("model")
                if kind == "model"
                else ", ".join(k for k, v in p.items() if v != stock().get(k))
                or "Default rules",
            )
        )
    return results


def edit_rule(rules, code, enabled, points, phrase, remove):
    if code in PROTECTED and (not enabled or points < DEFAULTS.get(code, 0)):
        raise HTTPException(422, "Core safety warnings cannot be disabled or reduced.")
    if code in TITLES:
        if remove or phrase:
            raise HTTPException(422, "Built-in rules cannot be deleted or renamed.")
        rules[code] = dict(enabled=enabled, points=points)
    elif re.fullmatch(r"custom_[a-z0-9_]{1,32}", code):
        if remove:
            if code not in rules:
                raise HTTPException(404, "Rule missing.")
            del rules[code]
        else:
            if (
                not phrase
                or len(phrase.strip()) < 4
                or (code not in rules and len(rules) >= len(TITLES) + 30)
            ):
                raise HTTPException(
                    422, "Use at least four characters and at most 30 custom rules."
                )
            rules[code] = dict(enabled=enabled, points=points, phrase=phrase.strip())
    else:
        raise HTTPException(422, "Invalid rule code.")
    return rules


def filter_evidence(response, rules, text, ocr, evidence_type):
    response.evidence = [
        e for e in response.evidence if rules.get(e.code, {}).get("enabled", True)
    ]
    for code, item in rules.items():
        if not item["enabled"] or not code.startswith("custom_"):
            continue
        phrase = item["phrase"]
        origins = [
            src
            for src, body in [("text", text), ("screenshot", ocr)]
            if phrase.casefold() in body.casefold()
        ]
        if origins:
            response.evidence.append(
                evidence_type(
                    code=code,
                    source=origins[0],
                    sources=origins,
                    excerpt=phrase,
                    explanation="This phrase matches a local screening rule. Confirm it with the employer.",
                )
            )


def weight(response, rules):
    codes = {e.code for e in response.evidence}
    seen = set()
    for c in response.score_components:
        if c.code in rules:
            seen.add(c.code)
            c.maximum = rules[c.code]["points"] if rules[c.code]["enabled"] else 0
            if c.points is not None:
                c.points = c.maximum if c.code in codes else 0
    for code in sorted(codes - seen):
        if code in rules and (points := rules[code]["points"]):
            response.score_components.append(
                ScoreComponent(
                    code=code,
                    label=TITLES.get(code, "Local rule"),
                    maximum=points,
                    points=points,
                )
            )


def rule_version(rules, rid):
    return RULES if rules == stock() else "local-" + rid
