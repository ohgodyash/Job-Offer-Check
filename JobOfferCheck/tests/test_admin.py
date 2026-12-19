"""Exercise the same API and persistence on SQLite and an isolated MySQL schema."""

import os
import json
import secrets
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select, func, inspect, create_engine, insert
from backend import storage as st
from backend import policy
from backend.main import app

client = TestClient(app)


def staff(key):
    return {"X-Staff-Key": key}


def permission(role):
    return (
        ["review", "evidence", "decide"]
        if role == "reviewer"
        else ["review", "evidence", "decide", "rules", "models", "users", "audit"]
    )


@pytest.fixture(autouse=True)
def isolated(tmp_path, monkeypatch):
    if os.environ.get("JOB_CHECK_MYSQL_TEST") == "1":
        from sqlalchemy.engine import make_url

        db_url = make_url(os.environ["DATABASE_URL"])
        if (db_url.host, db_url.username, db_url.database) != (
            "127.0.0.1",
            "test",
            "joboffertest",
        ):
            pytest.fail("Refusing to modify a non-test database")
    else:
        monkeypatch.setenv("DATABASE_URL", "sqlite:///" + str(tmp_path / "db.sqlite"))
    for k in [
        "VERIFY_COMPANIES",
        "VERIFY_RDAP",
        "VERIFY_JOB_BOARDS",
        "REVIEWER_TOKEN",
        "OFFLINE_EVALUATION",
        "EVIDENCE_MODEL",
        "REVIEWED_FUSION_SHA256",
    ]:
        monkeypatch.delenv(k, raising=False)
    monkeypatch.setenv("TEXT_MODEL", "baseline")
    monkeypatch.setenv("ADMIN_TOKEN", secrets.token_urlsafe(32))
    db_engine = st.database()
    if os.getenv("JOB_CHECK_MYSQL_TEST") == "1":
        assert db_engine.dialect.name == "mysql"
        with db_engine.begin() as db:
            for table in reversed(st.schema.sorted_tables):
                if table is not st.ledger:
                    db.execute(table.delete())
    yield


def admin_key():
    return staff(os.environ["ADMIN_TOKEN"])


def create(name="analyst", role="reviewer", headers=None):
    res = client.post(
        "/api/staff",
        headers=headers or admin_key(),
        json=dict(name=name, role=role, permissions=permission(role)),
    )
    assert res.status_code == 201, res.text
    return res.json()


def queue(headers):
    r = client.get("/api/review", headers=headers)
    assert r.status_code == 200, r.text
    return r.json()


def offer(shared=True):
    key = secrets.token_hex(32)
    data = {
        "text": "Company: Infosys\nRecruiter: Private Person\nContact private@othercompany.com\nCall +91 98765 45678. Pay an application fee of INR 459.",
        "save": True,
        "share": shared,
    }
    res = client.post("/api/analyze", headers={"X-Device-Key": key}, data=data)
    assert res.status_code == 200, res.text
    assert res.json()["saved_id"], res.json()["save_error"]
    return key, res.json()["saved_id"]


def test_schema_and_repeated_upgrade():
    db = st.database()
    st.migrate(db)
    assert set(st.schema.tables) <= set(inspect(db).get_table_names())
    with db.connect() as c:
        assert list(
            c.scalars(select(st.ledger.c.version).order_by(st.ledger.c.version))
        ) == [1, 2, 3]
    assert inspect(db).get_foreign_keys("entity_verifications")


def test_legacy_backfill(tmp_path):
    engine = create_engine("sqlite:///" + str(tmp_path / "old.sqlite"))
    with engine.begin() as c:
        st.reports.create(c)
        c.execute(
            insert(st.reports).values(
                id="example",
                owner="old",
                created=st.stamp(),
                summary=json.dumps(
                    dict(
                        flags=[dict(code="urgency", sources=["text"])],
                        checks={"vacancy": "unverified"},
                        score=23,
                        band="low",
                        versions={"rules": "2.2"},
                    )
                ),
                review="private",
            )
        )
    st.migrate(engine)
    st.migrate(engine)
    with engine.connect() as c:
        assert c.scalar(select(func.count()).select_from(st.features)) == 1
        assert c.scalar(select(st.risks.c.score)) == 23
        assert c.scalar(select(st.reports.c.review)) == "private"


def test_access_and_rotation(monkeypatch):
    a = create("operator", "admin")
    monkeypatch.delenv("ADMIN_TOKEN")
    assert client.get("/api/config").json()["review"]
    root = staff(a["key"])
    person = create(headers=root)
    key = staff(person["key"])
    assert queue(key)["name"] == "analyst"
    assert "accounts" not in queue(key)
    assert client.put("/api/settings?model=stack", headers=key).status_code == 403
    assert (
        client.post(
            "/api/staff",
            json=dict(name="other", role="admin", permissions=["review"]),
            headers=key,
        ).status_code
        == 403
    )
    path = "/api/staff/" + person["id"]
    assert (
        client.put(
            path,
            headers=root,
            json=dict(role="reviewer", permissions=["users", "review"]),
        ).status_code
        == 422
    )
    assert client.put(
        path, headers=root, json=dict(role="reviewer", permissions=["review"])
    ).is_success
    _, rid = offer()
    assert (
        client.put("/api/review/" + rid + "?status=reviewed", headers=key).status_code
        == 403
    )
    assert (
        client.get("/api/review/" + rid + "/evidence", headers=key).status_code == 403
    )
    result = client.post(path + "/rotate", headers=root)
    assert client.get("/api/review", headers=key).status_code == 403
    replacement = staff(result.json()["key"])
    assert queue(replacement)["permissions"] == ["review"]
    assert client.put(
        path,
        headers=root,
        json=dict(role="reviewer", permissions=["review"], enabled=False),
    ).is_success
    assert client.get("/api/review", headers=replacement).status_code == 403
    board = queue(root)
    assert person["key"] not in json.dumps(board)
    assert any(x["actor"] == "operator" for x in board["audit"])
    assert (
        client.post("/api/staff/" + a["id"] + "/rotate", headers=root).status_code
        == 409
    )


def test_evidence_consent_redaction_and_cascade():
    user, rid = offer()
    _, private = offer(False)
    key = staff(create()["key"])
    assert client.get(f"/api/review/{private}/evidence", headers=key).status_code == 404
    assert all(row["id"] != private for row in queue(key)["cases"])
    assert client.put(
        f"/api/review/{rid}?status=escalated&reason=possible_fraud", headers=key
    ).is_success
    response = client.get(f"/api/review/{rid}/evidence", headers=key)
    d = response.json()
    assert d["features"] and d["entities"] and any(x["entity_ids"] for x in d["checks"])
    assert d["decisions"][0]["reason"] == "possible_fraud"
    with st.database().connect() as db:
        body = (
            response.text
            + json.dumps(queue(key))
            + str(db.scalar(select(st.reports.c.summary).where(st.reports.c.id == rid)))
        )
        for secret in [
            "Private Person",
            "private@othercompany.com",
            "98765",
            "INR 459",
            "othercompany.com",
            user,
        ]:
            assert secret not in body
    assert "_fingerprints" not in response.text + json.dumps(queue(key))
    assert client.delete(
        "/api/history/" + rid, headers={"X-Device-Key": user}
    ).is_success
    assert client.get(f"/api/review/{rid}/evidence", headers=key).status_code == 404
    with st.database().connect() as db:
        for t in (st.decisions, st.features, st.entities, st.checks):
            assert (
                db.scalar(
                    select(func.count()).select_from(t).where(t.c.record_id == rid)
                )
                == 0
            )
        assert not db.scalar(select(st.risks.c.id).where(st.risks.c.id == rid))


def test_rule_revision_and_restore():
    root = admin_key()
    path = "/api/rules/custom_priority"
    rule = dict(points=25, phrase="reserve interview slot")
    assert (
        client.put(path, json=rule, headers=staff(create()["key"])).status_code == 403
    )
    assert (
        client.put(
            "/api/rules/secret_request",
            json=dict(points=0, enabled=False),
            headers=root,
        ).status_code
        == 422
    )
    assert client.put(path, json=rule, headers=root).is_success

    def analyze():
        return client.post(
            "/api/analyze",
            data={"text": "Please reserve interview slot for developer job."},
        ).json()

    b = analyze()
    assert any(
        i["code"] == "custom_priority" and i["points"] == 25
        for i in b["score_components"]
    )
    assert (
        b["versions"]["rules"].startswith("local-") and b["fraud_probability"] is None
    )
    initial = queue(root)["rule_history"][-1]["id"]
    assert client.put(path, json=dict(**rule, enabled=False), headers=root).is_success
    assert not any(i["code"] == "custom_priority" for i in analyze()["evidence"])
    assert client.put(path, json=dict(**rule, remove=True), headers=root).is_success
    assert client.post(
        "/api/versions/rules/" + initial + "/restore", headers=root
    ).is_success
    assert analyze()["versions"]["rules"] == st.RULES


def test_model_version_switch_and_rollback(monkeypatch, tmp_path):
    root = admin_key()
    assert client.put("/api/settings?model=distilbert", headers=root).is_success
    payload = queue(root)
    assert payload["model"] == "distilbert"
    assert (
        client.post("/api/analyze", data={"text": "Senior engineer job"}).json()[
            "text_model_used"
        ]
        == "distilbert"
    )
    old = payload["model_history"][-1]["id"]
    assert client.post(
        "/api/versions/model/" + old + "/restore", headers=root
    ).is_success
    assert client.get("/api/config").json()["default_model"] == "baseline"
    monkeypatch.setenv("BASELINE_MODEL_PATH", str(tmp_path / "absent"))
    assert policy.manifest("baseline") is None
    assert (
        client.post("/api/versions/model/" + old + "/restore", headers=root).status_code
        == 409
    )
    assert client.put("/api/settings?model=baseline", headers=root).status_code == 409


def test_bootstrap_personal_admin(monkeypatch, capsys):
    from backend import admin

    monkeypatch.delenv("ADMIN_TOKEN")
    monkeypatch.setattr("sys.argv", ["admin", "first-run"])
    admin.main()
    issued = capsys.readouterr().out.strip().splitlines()[-1]
    assert queue(staff(issued))["role"] == "admin"
    admin.main()
    assert not capsys.readouterr().out


def test_expiry_and_store_restart():
    from datetime import timedelta

    user, rid = offer()
    root = admin_key()
    reviewer = create()
    st.database().dispose()
    assert queue(staff(reviewer["key"]))["cases"][0]["id"] == rid
    with st.database().begin() as db:
        db.execute(
            st.reports.update()
            .where(st.reports.c.id == rid)
            .values(created=(st.now() - timedelta(days=32)).date().isoformat())
        )
    assert not queue(root)["cases"]
    assert (
        client.get("/api/review/" + rid + "/evidence", headers=root).status_code == 404
    )
    with st.database().connect() as db:
        assert not db.scalar(select(st.inputs.c.id).where(st.inputs.c.id == rid))


def test_summary_backfill_retains_consent_and_links():
    original = dict(
        score=51,
        band="medium",
        flags=[dict(code="urgency", sources=["text"])],
        checks={"vacancy": "unverified"},
        versions={"rules": "2.2"},
        components=[],
    )
    rid = st.uid()
    with st.database().begin() as db:
        db.execute(
            st.reports.insert().values(
                id=rid,
                owner="test",
                created=st.stamp(),
                summary=json.dumps(original),
                review="private",
            )
        )
        st.backfill(db)
        st.backfill(db)
        assert db.scalar(select(st.risks.c.score).where(st.risks.c.id == rid)) == 51
        assert (
            db.scalar(
                select(func.count())
                .select_from(st.checks)
                .where(st.checks.c.record_id == rid)
            )
            == 1
        )
        assert (
            db.scalar(select(st.reports.c.review).where(st.reports.c.id == rid))
            == "private"
        )
    assert not queue(admin_key())["cases"]


def test_administrator_permission_limits_and_model_integrity():
    user = create("operator", "admin")
    restricted = staff(user["key"])
    assert client.put(
        "/api/staff/" + user["id"],
        headers=admin_key(),
        json=dict(role="admin", permissions=["review", "audit"]),
    ).is_success
    page = queue(restricted)
    assert page["audit"] and not {"rulebook", "accounts", "releases"}.intersection(page)
    assert (
        client.put("/api/settings?model=baseline", headers=restricted).status_code
        == 403
    )
    assert (
        client.put(
            "/api/settings?model=baseline&expected=wrong", headers=admin_key()
        ).status_code
        == 409
    )
    assert (
        client.put(
            "/api/rules/urgency", json=dict(enabled=True, points=14), headers=restricted
        ).status_code
        == 403
    )
    assert (
        client.post(
            "/api/staff/" + user["id"] + "/rotate", headers=restricted
        ).status_code
        == 403
    )
