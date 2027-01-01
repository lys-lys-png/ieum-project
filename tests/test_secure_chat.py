"""Run against a dedicated PostgreSQL database with docs/c/option5-contract.sql applied."""

import json
import os
from concurrent.futures import ThreadPoolExecutor
from threading import Event
from types import SimpleNamespace
from uuid import uuid4

import httpx
import jwt
import psycopg
import pytest
from fastapi.testclient import TestClient

from gateway.main import production
from gateway.tests.test_production import env, keys, QUESTION  # noqa: F401

SOURCE = dict(doc_id="policy", page=2, chunk_id="part-1", version=3)
OPS = dict(
    tool="cw_alarms",
    region="ap-northeast-2",
    status="ok",
    observed_at="2026-12-24T08:00:00Z",
    data={"alarm_count": 1, "alarm_names": ["private"]},
)


@pytest.fixture
def live(env, monkeypatch, tmp_path):
    filename = os.getenv("IEUM_TEST_DSN_FILE")
    if not filename:
        pytest.skip("Set IEUM_TEST_DSN_FILE to a disposable PostgreSQL database")
    monkeypatch.setenv("CHAT_DSN_FILE", filename)
    monkeypatch.setenv("CHAT_ENABLED", "true")
    monkeypatch.setenv("CHAT_REFERENCES_ENABLED", "true")
    monkeypatch.setenv("CHAT_RESOLVE_PATH", "/rag/evidence/resolve")
    ctx = SimpleNamespace(calls=[], reply={}, resolved={}, fail=False, wait=None)
    with open(filename) as f:
        ctx.dsn = f.read().strip()

    def exchange(self, request):
        data = json.loads(request.read())
        ctx.calls.append((request.url.host, request.url.path, data))
        rid = request.headers["X-Request-ID"]
        assert "session_id" not in data and "revision" not in data
        token = request.headers["Authorization"].removeprefix("Bearer ")
        claims = jwt.decode(token, options={"verify_signature": False})
        assert claims["aud"] == "D" and claims["sub"] == "test-user"
        if ctx.wait:
            ctx.wait[0].set()
            assert ctx.wait[1].wait(4)
        if ctx.fail:
            raise httpx.ReadTimeout("simulated")
        if request.url.path == "/rag/evidence/resolve":
            assert data == SOURCE and claims["route"] == "EXTERNAL"
            return httpx.Response(
                200,
                json={
                    **SOURCE,
                    "classification": "GENERAL",
                    "status": "READY",
                    "excerpt": "approved excerpt",
                    **ctx.resolved,
                },
            )
        result = dict(request_id=rid, answer="ok", ops_evidence=[], sources=[])
        if request.url.host == "external-d.invalid":
            assert claims["route"] == "EXTERNAL"
            result["sources"] = [SOURCE]
            if data["include_ops"]:
                result["ops_evidence"] = [OPS]
        else:
            assert claims["route"] == "INTERNAL" and not data["include_ops"]
            if "reference_evidence" in data:
                result["reference_sources"] = [x["evidence_id"] for x in data["reference_evidence"]]
        return httpx.Response(200, json=result | ctx.reply)

    monkeypatch.setattr(httpx.HTTPTransport, "handle_request", exchange)
    with TestClient(production()) as client:
        ctx.client = client
        from hashlib import sha256

        ctx.roster = tmp_path / "ops"
        ctx.roster.write_text(sha256(b"test-user").hexdigest())
        monkeypatch.setenv("INFRA_READ_SUBS_FILE", str(ctx.roster))
        ctx.h = env.headers()
        ctx.sid = client.post("/chat/session", headers=ctx.h, json={"action": "create"}).json()[
            "session_id"
        ]

        def action(action, revision=None, eid=None, headers=None):
            return client.post(
                "/chat/session",
                headers=headers or ctx.h,
                json=dict(session_id=ctx.sid, action=action, revision=revision, evidence_id=eid),
            )

        def ask(rev, text=QUESTION, ids=None, **kw):
            return client.post(
                "/chat",
                headers=ctx.h,
                json=dict(session_id=ctx.sid, revision=rev, question=text, evidence_ids=ids or [], **kw),
            )

        ctx.action, ctx.ask = action, ask
        try:
            yield ctx
        finally:
            action("close")


def test_consent_and_lock_after_restart(live, env):
    c = live
    assert c.client.get("/ready").status_code == 200
    assert c.client.post("/chat", headers=c.h, json=dict(question=QUESTION)).status_code == 422
    assert c.action("status", headers=env.headers(sub="someone")).status_code == 404
    assert c.action("status", headers=env.headers(dept="HR")).status_code == 403
    reply = c.ask(0, "기밀")
    assert "answer" not in reply.json() and reply.json()["session"]["state"] == "PENDING"
    assert c.ask(1).status_code == 409
    assert c.action("cancel", 1).json()["state"] == "GENERAL"
    assert c.action("prepare", 2).status_code == 200
    assert c.action("confirm", 3).json()["state"] == "SECURE"
    assert not c.calls
    with TestClient(production()) as restarted:
        assert (
            restarted.post(
                "/chat/session", headers=c.h, json=dict(session_id=c.sid, action="status")
            ).json()["state"]
            == "SECURE"
        )
    assert c.action("cancel", 4).status_code == 409
    assert c.ask(4, include_ops=True).status_code == 403
    assert c.ask(4).status_code == 200
    c.fail = True
    timeout = c.ask(5)
    assert timeout.status_code == 503 and timeout.json()["error"]["code"] == "D_TIMEOUT"
    assert [x[0] for x in c.calls] == ["internal-d.invalid"] * 2


def test_selected_doc_and_ops_lifecycle(live, env):
    c = live
    choices = c.ask(0, include_ops=True).json()["session"]["evidence"]
    ids = [e["id"] for e in choices]
    assert len(ids) == 2 and "private" not in str(choices)
    assert c.action("select", 1, uuid4().hex).status_code == 409
    assert c.action("select", 1, ids[0]).status_code == 200
    assert c.action("select", 2, ids[1]).status_code == 200
    assert c.action("prepare", 3).status_code == 200
    assert c.action("confirm", 4).status_code == 200
    assert c.ask(4).status_code == 409
    assert c.action("select", 5, ids[0]).status_code == 409
    out = c.ask(5, ids=ids)
    assert out.status_code == 200 and "approved excerpt" not in out.text
    assert out.json()["reference_sources"] == ids
    refs = c.calls[-1][2]["reference_evidence"]
    assert refs[0]["excerpt"] == "approved excerpt" and refs[1]["data"] == {"alarm_count": 1}
    old = c.roster.read_text()
    c.roster.write_text("")
    assert (
        c.client.post(
            "/chat",
            headers=env.headers(),
            json=dict(session_id=c.sid, revision=6, question=QUESTION, evidence_ids=ids),
        ).status_code
        == 409
    )
    c.roster.write_text(old)
    c.reply = {"reference_sources": ["unrelated"]}
    assert c.ask(6, ids=ids).status_code == 502
    c.reply = {}
    with psycopg.connect(c.dsn) as db:
        db.execute("UPDATE ieum_chat.evidence SET expires_at=now() WHERE session_id=%s", (c.sid,))
    assert c.ask(6, ids=ids).status_code == 409
    assert c.action("status").json()["state"] == "SECURE"
    assert c.ask(6).status_code == 200
    assert all(host == "internal-d.invalid" for host, _, _ in c.calls[2:])
    assert c.action("close").status_code == 200
    assert c.ask(7).status_code == 404
    with psycopg.connect(c.dsn) as db:
        assert not db.execute(
            "SELECT id FROM ieum_chat.evidence WHERE session_id=%s", (c.sid,)
        ).fetchall()


@pytest.mark.parametrize(
    "patch,status",
    [
        ({"version": 4}, 502),
        ({"status": "DELETED"}, 502),
        ({"excerpt": "기밀"}, 502),
        ({"excerpt": "x" * 9000}, 413),
        ({"classification": "CONFIDENTIAL"}, 502),
    ],
)
def test_bad_resolution(live, patch, status):
    c = live
    eid = c.ask(0).json()["session"]["evidence"][0]["id"]
    c.resolved = patch
    assert c.action("select", 1, eid).status_code == status
    assert not c.action("status").json()["evidence"][0]["selected"]


def test_concurrent_switch(live):
    c = live
    c.wait = (Event(), Event())
    with ThreadPoolExecutor(2) as pool:
        answering = pool.submit(c.ask, 0)
        assert c.wait[0].wait(3)
        transition = pool.submit(c.action, "prepare", 0)
        c.wait[1].set()
        assert answering.result().status_code == 200
        assert transition.result().status_code == 409
    assert c.action("prepare", 1).status_code == 200
    assert c.action("confirm", 2).status_code == 200
    assert c.ask(0).status_code == 409
    assert len(c.calls) == 1


def test_unavailable_storage(live, monkeypatch, tmp_path):
    path = tmp_path / "bad"
    path.write_text("host=127.0.0.1 port=1 dbname=test")
    monkeypatch.setenv("CHAT_DSN_FILE", str(path))
    with TestClient(production()) as client:
        assert client.get("/ready").status_code == 503
        assert (
            client.post(
                "/chat", headers=live.h, json=dict(session_id=live.sid, revision=0, question=QUESTION)
            ).status_code
            == 503
        )
    assert not live.calls


def test_real_streamlit_gateway_flow(live, env, monkeypatch):
    from pathlib import Path
    from streamlit.testing.v1 import AppTest
    import streamlit as st

    c = live
    monkeypatch.setenv("GATEWAY_URL", "https://gateway.invalid")
    monkeypatch.setattr(
        st,
        "user",
        SimpleNamespace(is_logged_in=True, tokens={"access": c.h["Authorization"].split()[1]}),
    )

    def request(method, url, **kwargs):
        return c.client.request(
            method,
            url.removeprefix("https://gateway.invalid"),
            headers=kwargs["headers"],
            json=kwargs.get("json"),
        )

    monkeypatch.setattr(httpx, "request", request)
    app = AppTest.from_file(
        str(Path(__file__).resolve().parents[1] / "ui/entrypoint/streamlit_app.py"), default_timeout=10
    )

    def click(label):
        next(b for b in app.button if b.label == label).click().run()
        assert not app.exception and not app.error

    app.run()
    assert not app.exception and not app.error
    app.chat_input[0].set_value(QUESTION).run()
    click("근거 선택")
    app.chat_input[0].set_value("기밀 질문").run()
    assert len(c.calls) == 2 and app.warning
    click("동의하고 전환")
    assert c.calls[-1][0] == "internal-d.invalid"
    assert any("사용한 사전 근거" in t.value for t in app.text)
    old = app.session_state["session"]["session_id"]
    click("새 대화")
    assert old != app.session_state["session"]["session_id"]
    assert app.session_state["messages"] == []
    for sid in (old, app.session_state["session"]["session_id"]):
        c.client.post("/chat/session", headers=c.h, json=dict(session_id=sid, action="close"))


def test_expired_session_and_cleanup(live):
    from gateway.chat_store import Store

    c = live
    c.ask(0)
    with psycopg.connect(c.dsn) as db:
        db.execute(
            "UPDATE ieum_chat.sessions SET touched_at=now()-interval '31 min' WHERE id=%s", (c.sid,)
        )
    assert c.ask(1).status_code == 404
    Store().cleanup()
    with psycopg.connect(c.dsn) as db:
        assert not db.execute("SELECT id FROM ieum_chat.sessions WHERE id=%s", (c.sid,)).fetchall()


def test_missing_d_ack_and_audit(live, monkeypatch, caplog):
    import logging
    from gateway import audit

    c = live
    caplog.set_level(logging.INFO, logger="uvicorn.error")
    monkeypatch.setattr(audit.logger, "propagate", True)
    eid = c.ask(0).json()["session"]["evidence"][0]["id"]
    c.action("select", 1, eid)
    c.action("prepare", 2)
    c.action("confirm", 3)
    c.reply = {"reference_sources": None}
    assert c.ask(4, ids=[eid]).status_code == 502
    records = [json.loads(r.message) for r in caplog.records if "gateway_chat" in r.message]
    assert records[-1]["internal_attempts"] == 1 and records[-1]["external_attempts"] == 0
    assert records[0]["external_attempts"] == 1
    assert c.sid not in str(records) and eid not in str(records) and QUESTION not in str(records)


def test_old_rag_rollout(live, monkeypatch):
    monkeypatch.setenv("CHAT_REFERENCES_ENABLED", "false")
    c = live
    with TestClient(production()) as client:
        out = client.post(
            "/chat",
            headers=c.h,
            json=dict(question=QUESTION, include_ops=True, session_id=c.sid, revision=0),
        )
        assert out.json()["sources"] and out.json()["session"]["evidence"] == []
        assert c.action("prepare", 1).status_code == 200
        assert c.action("confirm", 2).status_code == 200
        reply = client.post(
            "/chat", headers=c.h, json=dict(question=QUESTION, session_id=c.sid, revision=3)
        )
        assert reply.status_code == 200
        assert "reference_evidence" not in c.calls[-1][2]


def test_tenant_boundary_and_removal(live):
    c = live
    eid = c.ask(0).json()["session"]["evidence"][0]["id"]
    other = c.client.post("/chat/session", headers=c.h, json={"action": "create"}).json()
    assert (
        c.client.post(
            "/chat/session",
            headers=c.h,
            json=dict(session_id=other["session_id"], revision=0, action="select", evidence_id=eid),
        ).status_code
        == 409
    )
    c.client.post(
        "/chat/session", headers=c.h, json=dict(session_id=other["session_id"], action="close")
    )
    assert c.action("select", 1, eid).status_code == 200
    assert c.action("remove", 2, eid).json()["evidence"] == []
    assert c.action("select", 3, eid).status_code == 409


def test_exact_utf8_budget_and_rollback(live):
    c = live
    eid = c.ask(0).json()["session"]["evidence"][0]["id"]
    ref = dict(evidence_id=eid, kind="document", **SOURCE, excerpt="한글" * 800 + "😀")
    ref["excerpt"] += "x" * (8192 - len(json.dumps([ref], ensure_ascii=False).encode()))
    assert len(json.dumps([ref], ensure_ascii=False).encode()) == 8192
    c.resolved = {"excerpt": ref["excerpt"] + "!"}
    rejected = c.action("select", 1, eid)
    assert rejected.status_code == 413 and rejected.json()["error"]["code"] == "EVIDENCE_TOO_LARGE"
    status = c.action("status").json()
    assert status["revision"] == 1 and not status["evidence"][0]["selected"]
    c.resolved = {"excerpt": ref["excerpt"]}
    assert c.action("select", 1, eid).status_code == 200
    c.action("prepare", 2)
    c.action("confirm", 3)
    result = c.ask(4, ids=[eid])
    assert result.status_code == 200 and "excerpt" not in result.text
    assert c.calls[-1][2]["reference_evidence"] == [ref]


def test_eight_selected_ninth_rejected_before_resolve(live):
    c = live
    c.reply = {"sources": [SOURCE] * 9}
    ids = [e["id"] for e in c.ask(0).json()["session"]["evidence"]]
    c.reply = {}
    for revision, eid in enumerate(ids[:8], 1):
        assert c.action("select", revision, eid).status_code == 200
    assert len(ids) == len(c.calls) == 9
    assert c.action("select", 9, ids[8]).status_code == 413
    assert len(c.calls) == 9
    assert sum(e["selected"] for e in c.action("status").json()["evidence"]) == 8
    c.action("prepare", 9)
    c.action("confirm", 10)
    assert c.ask(11, ids=ids).status_code == 422
    for bad in (ids[:7], ids[:7] + [ids[0]]):
        c.reply = {"reference_sources": bad}
        assert c.ask(11, ids=ids[:8]).status_code == 502
    c.reply = {}
    assert c.ask(11, ids=ids[:8]).json()["reference_sources"] == ids[:8]


def test_d_oversize_does_not_become_pdf_error(live, monkeypatch):
    c = live
    eid = c.ask(0).json()["session"]["evidence"][0]["id"]
    c.action("select", 1, eid)
    c.action("prepare", 2)
    c.action("confirm", 3)

    def reject(self, request):
        assert request.url.host == "internal-d.invalid"
        return httpx.Response(413, json={"error": {"code": "EVIDENCE_TOO_LARGE"}})

    with monkeypatch.context() as patch:
        patch.setattr(httpx.HTTPTransport, "handle_request", reject)
        response = c.ask(4, ids=[eid])
        assert response.status_code == 413
        assert response.json()["error"]["code"] == "EVIDENCE_TOO_LARGE"
    assert c.action("remove", 4, eid).status_code == 200
    assert c.ask(5).status_code == 200
