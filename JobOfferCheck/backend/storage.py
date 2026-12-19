"""Append-only migration ledger shared by SQLite and MySQL."""

from functools import lru_cache
from pathlib import Path
from threading import RLock
from datetime import datetime, timezone
import json
import os
import secrets

from fastapi import HTTPException
from sqlalchemy import (
    Boolean,
    Column,
    Float,
    ForeignKey,
    Integer,
    MetaData,
    String,
    Table,
    Text,
    create_engine,
    event,
    insert,
    select,
)

ROOT = Path(__file__).resolve().parents[1]
RULES = "2.2"
schema = MetaData()


def now():
    return datetime.now(timezone.utc)


def stamp():
    return now().isoformat(timespec="microseconds").replace("+00:00", "Z")


def uid():
    return secrets.token_hex(16)


def pk():
    return Column("id", String(32), primary_key=True)


def field(name, size=64):
    return Column(name, String(size), nullable=False)


def ref(name, table, **kw):
    return Column(name, String(32), ForeignKey(table + ".id", ondelete="CASCADE"), **kw)


ledger = Table(
    "schema_migrations",
    schema,
    Column("version", Integer, primary_key=True, autoincrement=False),
    field("name"),
    field("applied_at", 32),
)
reports = Table(
    "assessments",
    schema,
    pk(),
    Column("owner", String(64), index=True),
    Column("created", String(30), index=True),
    Column("summary", Text),
    Column("review", String(20)),
)
audit = Table(
    "audit",
    schema,
    pk(),
    Column("at", String(30)),
    Column("actor", String(20)),
    Column("action", String(80)),
)
config = Table(
    "settings",
    schema,
    Column("name", String(32), primary_key=True),
    Column("value", String(40)),
)
inputs = Table(
    "input_records",
    schema,
    ref("id", "assessments", primary_key=True),
    field("input_type"),
    field("submitted_at", 32),
)
features = Table(
    "evidence_features",
    schema,
    pk(),
    ref("record_id", "input_records", nullable=False, index=True),
    field("name", 96),
    field("source_type", 96),
    Column("value", Float),
    field("kind", 24),
)
entities = Table(
    "extracted_entities",
    schema,
    pk(),
    ref("record_id", "input_records", nullable=False, index=True),
    field("type"),
    field("value", 32),
    field("source_location", 24),
)
checks = Table(
    "verification_results",
    schema,
    pk(),
    ref("record_id", "input_records", nullable=False, index=True),
    field("code"),
    field("status", 24),
    field("source"),
    field("checked_at", 32),
)
links = Table(
    "entity_verifications",
    schema,
    ref("entity_id", "extracted_entities", primary_key=True),
    ref("verification_id", "verification_results", primary_key=True),
)
risks = Table(
    "risk_assessments",
    schema,
    ref("id", "input_records", primary_key=True),
    Column("probability", Float),
    Column("category", String(16)),
    Column("score", Integer),
    Column("model_version", String(96)),
    Column("rule_version", String(64)),
    Column("versions", Text, nullable=False),
)
accounts = Table(
    "staff_accounts",
    schema,
    pk(),
    Column("name", String(20), unique=True, nullable=False),
    field("role", 12),
    Column("digest", String(64), unique=True, nullable=False),
    Column("enabled", Boolean, nullable=False),
    field("created", 32),
)
grants = Table(
    "staff_permissions",
    schema,
    ref("account_id", "staff_accounts", primary_key=True),
    Column("permission", String(24), primary_key=True),
)
revisions = Table(
    "policy_revisions",
    schema,
    pk(),
    field("kind", 12),
    field("actor", 20),
    field("created", 32),
    Column("payload", Text, nullable=False),
    field("digest"),
    Column("previous", String(32)),
)
decisions = Table(
    "review_decisions",
    schema,
    pk(),
    ref("record_id", "input_records", nullable=False, index=True),
    field("actor", 20),
    field("status", 20),
    field("reason"),
    field("created", 32),
)
audit_actors = Table(
    "audit_principals",
    schema,
    ref("id", "audit", primary_key=True),
    field("role", 12),
    Column("account_id", String(32), ForeignKey("staff_accounts.id")),
)


def index_report(db, rid, created, summary, response=None):
    """No free text, observed values, file paths or external URLs in review tables."""
    sources = response.sources if response else {}
    modes = set(sources)
    if response and any(
        c.code == "screenshot_ocr" and c.status != "not_applicable"
        for c in response.checks
    ):
        modes.add("screenshot")
    db.execute(
        inputs.insert().values(
            id=rid, input_type="+".join(sorted(modes)) or "legacy", submitted_at=created
        )
    )
    versions = summary.get("versions", {})
    db.execute(
        risks.insert().values(
            id=rid,
            score=summary.get("score"),
            category=summary.get("band"),
            probability=summary.get("probability"),
            versions=json.dumps(versions),
            model_version=versions.get("fusion") or versions.get(summary.get("model")),
            rule_version=versions.get("rules"),
        )
    )
    values = []

    def feature(kind, name, value, location):
        values.append(
            dict(
                id=uid(),
                record_id=rid,
                kind=kind,
                name=name,
                value=value,
                source_type=location,
            )
        )

    for item in summary.get("flags", []):
        feature("warning", item["code"], 1, ",".join(item["sources"]))
    for row in summary.get("components", []):
        feature("points", row["code"], row["points"], "scoring")
    if response:
        if response.text_fraud_score is not None:
            feature(
                "model", "text_fraud_score", response.text_fraud_score, "text_analysis"
            )
        if response.score_kind == "learned_fusion":
            for k, v in response.fusion["logit_terms"].items():
                feature("log_odds", k, v, "fusion")
    if values:
        db.execute(features.insert(), values)
    # Only case-local ordinals persist. Entity text never leaves this function.
    items = []
    aliases: dict = {}
    for source, fields in sources.items():
        for kind, raw in fields.items():
            for val in raw:
                tag = aliases.setdefault((kind, val.casefold()), str(len(aliases) + 1))
                items.append((uid(), kind, source, tag, val))
    if items:
        db.execute(
            entities.insert(),
            [
                dict(
                    id=i, record_id=rid, type=k, value="Item " + tag, source_location=s
                )
                for i, k, s, tag, _ in items
            ],
        )
    matches = {
        "company": ("company_names",),
        "company_registration": ("company_names",),
        "lei": ("company_names",),
        "recruiter": ("recruiter_names", "emails"),
        "published_contact": ("emails",),
        "signatory": ("recruiter_names", "emails"),
        "vacancy": ("job_ids", "locations", "roles"),
        "url_verification": ("domains",),
        "official_domain": ("domains",),
        "rdap": ("domains",),
    }
    outcomes = []
    joins = []
    observations = (
        {c.code: c.observed_value for c in response.checks} if response else {}
    )
    for code, status in summary.get("checks", {}).items():
        if status == "not_applicable":
            continue
        cid = uid()
        source = {
            "text_analysis": "text model",
            "screenshot_ocr": "local OCR",
            "lei": "GLEIF",
            "rdap": "RDAP",
            "agency": "agency registry",
            "signatory": "agency registry",
            "company_registration": "MCA snapshot",
            "recruiter": "employer directory",
            "vacancy": "archive" if status == "read" else "job board",
        }.get(code, "device history" if code.startswith("duplicate") else "registry")
        outcomes.append(
            dict(
                id=cid,
                record_id=rid,
                code=code,
                status=status,
                source=source,
                checked_at=created,
            )
        )
        for i, kind, location, _, val in items:
            matched = kind in matches.get(code, ())
            if matched and kind == "domains":
                # Only link a domain when the check identifies it or it is the submitted URL.
                observed = (observations.get(code) or "").casefold().split("/")[0]
                matched = (
                    val.casefold() == observed
                    if observed and code != "rdap"
                    else (location == "url" and code != "official_domain")
                )
            if matched and code == "published_contact":
                matched = val.casefold() == (observations.get(code) or "").casefold()
            if code.startswith("email_domain_") and kind == "emails":
                matched = val.rpartition("@")[2].casefold() == observations.get(code)
            if matched:
                joins.append(dict(entity_id=i, verification_id=cid))
    if outcomes:
        db.execute(checks.insert(), outcomes)
    if joins:
        db.execute(links.insert(), joins)


def backfill(db):
    while True:
        batch = (
            db.execute(
                select(reports).where(~reports.c.id.in_(select(inputs.c.id))).limit(100)
            )
            .mappings()
            .all()
        )
        if not batch:
            break
        for row in batch:
            index_report(db, row.id, row.created, json.loads(row.summary))


MIGRATIONS = [
    ("legacy_store", [reports, audit, config], None),
    (
        "relational_evidence",
        [inputs, features, entities, checks, links, risks],
        backfill,
    ),
    (
        "staff_and_versions",
        [accounts, grants, revisions, decisions, audit_actors],
        None,
    ),
]


def migrate(engine):
    with engine.connect() as db:
        mysql = engine.dialect.name == "mysql"
        if mysql:
            if (
                db.exec_driver_sql(
                    "SELECT GET_LOCK(CONCAT('jobcheck_',LEFT(SHA2(DATABASE(),256),32)),20)"
                ).scalar()
                != 1
            ):
                raise RuntimeError("Database migration lock timed out")
        else:
            db.exec_driver_sql("BEGIN IMMEDIATE")
        try:
            ledger.create(db, checkfirst=True)
            rows = db.execute(
                select(ledger.c.version, ledger.c.name).order_by(ledger.c.version)
            ).all()
            if rows != [(i + 1, r[0]) for i, r in enumerate(MIGRATIONS[: len(rows)])]:
                raise RuntimeError("Unknown migration history")
            for i, (name, tables, upgrade) in enumerate(MIGRATIONS, 1):
                if i <= len(rows):
                    continue
                for table in tables:
                    table.create(db, checkfirst=True)
                if upgrade:
                    upgrade(db)
                db.execute(
                    insert(ledger).values(version=i, name=name, applied_at=stamp())
                )
            db.commit()
        except Exception:
            db.rollback()
            raise
        finally:
            if mysql:
                db.exec_driver_sql(
                    "SELECT RELEASE_LOCK(CONCAT('jobcheck_',LEFT(SHA2(DATABASE(),256),32)))"
                )


lock = RLock()


@lru_cache(maxsize=8)
def connect(url):
    engine = create_engine(url, pool_pre_ping=True, hide_parameters=True)
    if engine.dialect.name == "sqlite":

        @event.listens_for(engine, "connect")
        def enable_foreign_keys(conn, _):
            conn.execute("PRAGMA foreign_keys=ON")

    migrate(engine)
    return engine


def database():
    url = os.getenv("DATABASE_URL")
    if not url:
        folder = ROOT / ".local"
        folder.mkdir(mode=0o700, exist_ok=True)
        url = "sqlite:///" + str(folder / "history.sqlite3")
    if not url.startswith(("sqlite:///", "mysql+pymysql://")):
        raise HTTPException(503, "Unsupported database.")
    with lock:
        return connect(url)
