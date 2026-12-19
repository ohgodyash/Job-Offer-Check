"""Device histories and individually authenticated, permission-checked staff actions."""

import hashlib
import json
import os
import re
import secrets
from datetime import timedelta
from typing import Literal

from fastapi import APIRouter, Header, HTTPException
from pydantic import BaseModel, Field, ConfigDict
from sqlalchemy import select, insert, update, delete
from sqlalchemy.exc import IntegrityError

from backend import storage as st, policy
from backend.storage import (
    accounts,
    grants,
    audit,
    decisions,
    reports,
    now,
    uid,
    stamp,
    database,
    revisions,
    RULES as RULES,
)

router = APIRouter(prefix="/api")
Permission = Literal[
    "review", "evidence", "decide", "users", "rules", "models", "audit"
]
RIGHTS: dict[str, set[Permission]] = {
    "admin": {"review", "evidence", "decide", "users", "rules", "models", "audit"},
    "reviewer": {"review", "evidence", "decide"},
}


def legacy_enabled():
    return any(len(os.getenv(k + "_TOKEN", "")) >= 24 for k in ("ADMIN", "REVIEWER"))


def staff_enabled():
    if legacy_enabled():
        return True
    with database().connect() as db:
        return bool(
            db.scalar(
                select(accounts.c.id).where(accounts.c.enabled.is_(True)).limit(1)
            )
        )


def model_setting():
    return policy.runtime()[0]


def owner(token):
    if not re.fullmatch("[a-f0-9]{64}", token):
        raise HTTPException(401, "Missing device key.")
    return hashlib.sha256(token.encode()).hexdigest()


def principal(db, token, permission="review"):
    if 24 <= len(token) <= 180:
        key = hashlib.sha256(token.encode()).hexdigest()
        row = (
            db.execute(
                select(accounts)
                .where(accounts.c.digest == key, accounts.c.enabled.is_(True))
                .with_for_update()
            )
            .mappings()
            .first()
        )
        if row:
            rights = (
                set(
                    db.scalars(
                        select(grants.c.permission).where(grants.c.account_id == row.id)
                    )
                )
                & RIGHTS[row.role]
            )
            if permission in rights:
                return dict(
                    id=row.id, name=row.name, role=row.role, permissions=sorted(rights)
                )
        for role in RIGHTS:
            secret = os.getenv(role.upper() + "_TOKEN", "")
            if (
                secret
                and secrets.compare_digest(secret.encode(), token.encode())
                and permission in RIGHTS[role]
            ):
                return dict(
                    id=None,
                    name="legacy-" + role,
                    role=role,
                    permissions=sorted(RIGHTS[role]),
                )
    raise HTTPException(403, "Staff key rejected or permission denied.")


def log(db, actor, action):
    ident = uid()
    db.execute(
        insert(audit).values(id=ident, at=stamp(), actor=actor["name"], action=action)
    )
    db.execute(
        insert(st.audit_actors).values(
            id=ident, account_id=actor["id"], role=actor["role"]
        )
    )


def prune(db):
    cutoff = (
        (now() - timedelta(days=30))
        .isoformat(timespec="microseconds")
        .replace("+00:00", "Z")
    )
    db.execute(delete(reports).where(reports.c.created < cutoff))
    db.execute(delete(audit).where(audit.c.at < cutoff))


def recent_signatures(token):
    uid = owner(token)
    cutoff = (
        (now() - timedelta(days=30))
        .isoformat(timespec="microseconds")
        .replace("+00:00", "Z")
    )
    with database().connect() as db:
        query = (
            select(reports.c.summary)
            .where(reports.c.owner == uid, reports.c.created >= cutoff)
            .order_by(reports.c.created.desc())
            .limit(100)
        )
        return [json.loads(row).get("_fingerprints", {}) for row in db.scalars(query)]


def save(response, token, shared, fingerprints=None):
    uid = owner(token)
    rid = st.uid()
    created = stamp()
    summary = dict(
        _fingerprints=fingerprints or {},
        probability=response.fraud_probability,
        verdict=response.verdict,
        score_kind=response.score_kind,
        score=None if response.domain_only else response.risk_score,
        band=None if response.domain_only else response.risk_band,
        model=response.text_model_used,
        versions=response.versions,
        flags=[dict(code=e.code, sources=e.sources) for e in response.evidence],
        checks={check.code: check.status for check in response.checks},
        components=[item.model_dump() for item in response.score_components],
        actions=response.actions,
    )
    with database().begin() as db:
        prune(db)
        db.execute(
            insert(reports).values(
                id=rid,
                owner=uid,
                summary=json.dumps(summary),
                created=created,
                review="pending" if shared else "private",
            )
        )
        st.index_report(db, rid, created, summary, response)
    return rid


def listing(db, condition):
    rows = db.execute(
        select(reports).where(condition).order_by(reports.c.created.desc()).limit(100)
    ).mappings()
    return [
        dict(
            id=r.id,
            created=r.created,
            review=r.review,
            **{k: v for k, v in json.loads(r.summary).items() if k != "_fingerprints"},
        )
        for r in rows
    ]


@router.get("/history")
def history(x_device_key: str = Header("")):
    uid = owner(x_device_key)
    with database().begin() as db:
        prune(db)
        return listing(db, reports.c.owner == uid)


@router.delete("/history/{rid}")
def remove(rid: str, x_device_key: str = Header("")):
    uid = owner(x_device_key)
    with database().begin() as db:
        result = db.execute(
            delete(reports).where(reports.c.id == rid, reports.c.owner == uid)
        )
        if not result.rowcount:
            raise HTTPException(404, "Record not found.")
    return {"deleted": True}


class Strict(BaseModel):
    model_config = ConfigDict(extra="forbid")


class Access(Strict):
    role: Literal["admin", "reviewer"]
    permissions: list[Permission]
    enabled: bool = True


class NewAccount(Access):
    name: str = Field(pattern="^[a-z][a-z0-9_.-]{2,19}$")


def grant(db, ident, item):
    rights = set(item.permissions)
    if not rights.issubset(RIGHTS[item.role]) or "review" not in rights:
        raise HTTPException(
            422, "Invalid permissions for role. Queue access is required."
        )
    db.execute(delete(grants).where(grants.c.account_id == ident))
    db.execute(
        insert(grants), [dict(account_id=ident, permission=k) for k in sorted(rights)]
    )


def new_key():
    return "joc_" + secrets.token_urlsafe(32)


def create_account(db, item, actor):
    if item.name in ("legacy-admin", "legacy-reviewer", "system", "admin", "reviewer"):
        raise HTTPException(422, "Reserved account name.")
    ident = uid()
    token = new_key()
    try:
        db.execute(
            accounts.insert().values(
                id=ident,
                name=item.name,
                role=item.role,
                enabled=item.enabled,
                digest=hashlib.sha256(token.encode()).hexdigest(),
                created=stamp(),
            )
        )
    except IntegrityError as e:
        raise HTTPException(409, "That account already exists.") from e
    grant(db, ident, item)
    log(db, actor, "created " + item.name + " as " + item.role)
    return dict(id=ident, key=token)


@router.post("/staff", status_code=201)
def add_account(item: NewAccount, x_staff_key: str = Header("")):
    with database().begin() as db:
        return create_account(db, item, principal(db, x_staff_key, "users"))


def target(db, ident, actor):
    if actor["id"] == ident:
        raise HTTPException(409, "A different administrator must change your account.")
    name = db.scalar(
        select(accounts.c.name).where(accounts.c.id == ident).with_for_update()
    )
    if not name:
        raise HTTPException(404, "Unknown account.")
    return name


@router.put("/staff/{ident}")
def edit_account(ident: str, item: Access, x_staff_key: str = Header("")):
    with database().begin() as db:
        actor = principal(db, x_staff_key, "users")
        name = target(db, ident, actor)
        grant(db, ident, item)
        db.execute(
            update(accounts)
            .where(accounts.c.id == ident)
            .values(role=item.role, enabled=item.enabled)
        )
        log(
            db,
            actor,
            ("updated " if item.enabled else "disabled ") + name + " as " + item.role,
        )
    return dict(updated=True)


@router.post("/staff/{ident}/rotate")
def rotate(ident: str, x_staff_key: str = Header("")):
    with database().begin() as db:
        actor = principal(db, x_staff_key, "users")
        name = target(db, ident, actor)
        token = new_key()
        db.execute(
            update(accounts)
            .where(accounts.c.id == ident)
            .values(digest=hashlib.sha256(token.encode()).hexdigest())
        )
        log(db, actor, "rotated key for " + name)
    return dict(key=token)


def roster(db):
    permissions: dict = {}
    for ident, permission in db.execute(select(grants)):
        permissions.setdefault(ident, []).append(permission)
    return [
        dict(
            id=r.id,
            name=r.name,
            enabled=r.enabled,
            role=r.role,
            permissions=permissions.get(r.id, []),
        )
        for r in db.execute(select(accounts).order_by(accounts.c.name))
    ]


def shared_record(db, rid):
    target_row = db.scalar(
        select(reports.c.id)
        .where(reports.c.id == rid, reports.c.review != "private")
        .with_for_update()
    )
    if not target_row:
        raise HTTPException(404, "Record not found.")


@router.get("/review")
def review(x_staff_key: str = Header("")):
    with database().begin() as db:
        actor = principal(db, x_staff_key)
        rights = actor["permissions"]
        prune(db)
        log(db, actor, "opened review queue")
        result = dict(
            **actor,
            cases=listing(db, reports.c.review != "private"),
            audit=[],
            rules=RULES,
        )
        if "users" in rights:
            result.update(
                accounts=roster(db), rights={k: sorted(v) for k, v in RIGHTS.items()}
            )
        if "audit" in rights:
            result["audit"] = [
                dict(r)
                for r in db.execute(
                    select(audit, st.audit_actors.c.role)
                    .outerjoin(st.audit_actors)
                    .order_by(audit.c.at.desc())
                    .limit(100)
                ).mappings()
            ]
        if "rules" in rights:
            row = policy.active(db, "rules")
            rules = json.loads(row.payload) if row else policy.stock()
            result.update(
                rulebook=rules,
                rule_history=policy.version_list(db, "rules"),
                protected=sorted(policy.PROTECTED),
                rules=policy.rule_version(rules, row.id if row else None),
            )
        if "models" in rights:
            try:
                result["model"] = policy.snapshot(db)[0]
            except HTTPException:
                result["model"] = "unavailable"
            result["releases"] = {m: policy.manifest(m) for m in policy.MODELS}
            result["release_ids"] = {
                m: policy.digest(spec) for m, spec in result["releases"].items()
            }
            result["model_history"] = policy.version_list(db, "model")
        return result


@router.get("/review/{rid}/evidence")
def detail(rid: str, x_staff_key: str = Header("")):
    with database().begin() as db:
        actor = principal(db, x_staff_key, "evidence")
        prune(db)
        shared_record(db, rid)
        log(db, actor, "read evidence " + rid)

        def rows(table):
            return [
                dict(r)
                for r in db.execute(
                    select(table).where(table.c.record_id == rid)
                ).mappings()
            ]

        grouped: dict = {}
        for ent, check in db.execute(
            select(st.links)
            .join(st.entities, st.entities.c.id == st.links.c.entity_id)
            .where(st.entities.c.record_id == rid)
        ):
            grouped.setdefault(check, []).append(ent)
        checks = rows(st.checks)
        for item in checks:
            item["entity_ids"] = grouped.get(item["id"], [])
        return dict(
            input_type=db.scalar(
                select(st.inputs.c.input_type).where(st.inputs.c.id == rid)
            ),
            features=rows(st.features),
            entities=rows(st.entities),
            checks=checks,
            decisions=rows(decisions),
        )


@router.put("/review/{rid}")
def decide(
    rid: str,
    status: Literal["reviewed", "escalated", "pending"],
    reason: Literal[
        "checked",
        "possible_fraud",
        "insufficient_evidence",
        "possible_false_positive",
        "needs_confirmation",
    ] = "checked",
    x_staff_key: str = Header(""),
):
    with database().begin() as db:
        actor = principal(db, x_staff_key, "decide")
        prune(db)
        shared_record(db, rid)
        db.execute(update(reports).where(reports.c.id == rid).values(review=status))
        db.execute(
            insert(decisions).values(
                id=uid(),
                record_id=rid,
                actor=actor["name"],
                created=stamp(),
                reason=reason,
                status=status,
            )
        )
        log(db, actor, f"{status} {rid}")
    return {"review": status}


class Rule(Strict):
    enabled: bool = True
    points: int = Field(ge=0, le=60)
    phrase: str = Field(default="", max_length=100)
    remove: bool = False
    expected: str | None = None


@router.put("/rules/{code}")
def edit_rule(code: str, item: Rule, x_staff_key: str = Header("")):
    with database().begin() as db:
        actor = principal(db, x_staff_key, "rules")
        db.execute(select(st.ledger).where(st.ledger.c.version == 3).with_for_update())
        row = policy.active(db, "rules")
        rules = json.loads(row.payload) if row else policy.stock()
        if item.expected and item.expected != policy.rule_version(
            rules, row.id if row else None
        ):
            raise HTTPException(409, "The rules have changed. Reload before editing.")
        policy.edit_rule(
            rules, code, item.enabled, item.points, item.phrase, item.remove
        )
        rid = policy.publish(db, "rules", rules, actor["name"])
        log(db, actor, "rule " + code + " " + rid)
        return dict(revision=rid)


@router.put("/settings")
def setting(
    model: Literal["baseline", "distilbert", "stack"],
    x_staff_key: str = Header(""),
    expected: str | None = None,
):
    with database().begin() as db:
        actor = principal(db, x_staff_key, "models")
        db.execute(select(st.ledger).where(st.ledger.c.version == 3).with_for_update())
        spec = policy.manifest(model)
        if expected and policy.digest(spec) != expected:
            raise HTTPException(409, "The model changed. Refresh before activation.")
        rid = policy.publish(db, "model", spec, actor["name"])
        log(db, actor, f"selected {model} {rid}")
    return dict(model=model, revision=rid)


@router.post("/versions/{kind}/{ident}/restore")
def restore(kind: Literal["rules", "model"], ident: str, x_staff_key: str = Header("")):
    with database().begin() as db:
        actor = principal(db, x_staff_key, "rules" if kind == "rules" else "models")
        db.execute(select(st.ledger).where(st.ledger.c.version == 3).with_for_update())
        row = (
            db.execute(
                select(revisions).where(
                    revisions.c.kind == kind, revisions.c.id == ident
                )
            )
            .mappings()
            .first()
        )
        if not row:
            raise HTTPException(404, "Unknown revision.")
        payload = json.loads(row.payload)
        if policy.digest(payload) != row.digest:
            raise HTTPException(409, "Revision checksum mismatch.")
        rid = policy.publish(db, kind, payload, actor["name"])
        log(db, actor, "restored " + kind + " " + ident)
        return dict(revision=rid)
