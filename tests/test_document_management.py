"""C registration list and deletion. Never calls a live E API."""
import sqlite3
import os
from pathlib import Path
from uuid import uuid4

import httpx
import pytest
from fastapi.testclient import TestClient
from gateway.main import production
from gateway.tests.test_production import DOC, JOB, env, keys, upload

PATH = "/documents/" + DOC


def page(e, **kwargs):
    return e.client.get("/documents", headers=e.headers(**kwargs))


def test_list_scope_and_pagination(env):
    assert upload(env).status_code == 202
    assert page(env, role="employee").status_code == 403
    for denied in (dict(dept="HR"), dict(sub="other"), dict(grade="general")):
        assert page(env, **denied).json() == {"items": [], "has_more": False}
    with sqlite3.connect(os.environ["DOCUMENT_STATE_DB"]) as db:
        second = str(uuid4())
        for uid in (second, second):
            db.execute("""INSERT INTO registrations
                SELECT ?,?,owner,dept,grade,route,endpoint FROM registrations WHERE job=?""",
                (str(uuid4()), uid, JOB))
    for offset, uid in enumerate((second, DOC)):
        reply = env.client.get(f"/documents?limit=1&offset={offset}", headers=env.headers())
        assert reply.json() == {"items": [{"document_id": uid, "classification": "confidential"}],
                                "has_more": offset == 0}
    for bad in ("limit=0", "limit=51", "offset=-1"):
        assert env.client.get("/documents?" + bad, headers=env.headers()).status_code == 422
    assert len(env.calls) == 1


def test_delete_scope(env, monkeypatch):
    assert upload(env).status_code == 202
    for kwargs, code in [
        (dict(role="employee"), 403), (dict(grade="general"), 403),
        (dict(sub="other"), 404), (dict(dept="HR"), 404),
    ]:
        assert env.client.delete(PATH, headers=env.headers(**kwargs)).status_code == code
    assert env.client.delete(PATH).status_code == 401
    assert env.client.delete("/documents/not-a-uuid", headers=env.headers()).status_code == 422
    monkeypatch.setenv("INTERNAL_DOCUMENT_URL", "https://changed.invalid")
    with TestClient(production()) as client:
        assert client.delete(PATH, headers=env.headers()).status_code == 503
    assert len(env.calls) == 1


def test_independent_permissions(env, monkeypatch):
    import gateway.document_routes as routes
    assert upload(env).status_code == 202
    original = routes.allowed
    for denied in ("document:list", "document:delete"):
        monkeypatch.setattr(routes, "allowed",
                            lambda u, p: p != denied and original(u, p))
        if denied == "document:list":
            assert page(env).status_code == 403
        else:
            assert page(env).status_code == 200
            assert env.client.delete(PATH, headers=env.headers()).status_code == 403
    assert len(env.calls) == 1


@pytest.mark.parametrize("grade,host", [("general", "external"), ("confidential", "internal"),
                                         ("unclassified", "internal")])
@pytest.mark.parametrize("result,expected", [
    (200, 200), (204, 200), (202, 502), (404, 404), (409, 409), (405, 502),
    (401, 502), (503, 503), ("timeout", 503), ("wrong_id", 502), ("wrong_status", 502),
])
def test_delete_receipt(env, monkeypatch, grade, host, result, expected):
    assert upload(env, grade).status_code == 202
    calls = []

    def exchange(self, request):
        assert request.method == "DELETE"
        assert request.headers["authorization"].startswith("Bearer ")
        calls.append(str(request.url))
        if result == "timeout":
            raise httpx.ReadTimeout("mock")
        if result == 204:
            return httpx.Response(204)
        return httpx.Response(result if isinstance(result, int) else 200, json={
            "document_id": str(uuid4()) if result == "wrong_id" else DOC,
            "status": "READY" if result == "wrong_status" else "DELETED",
            "raw": "hidden",
        })

    monkeypatch.setattr(httpx.HTTPTransport, "handle_request", exchange)
    reply = env.client.delete(PATH + "?route=external&department=HR", headers=env.headers())
    assert reply.status_code == expected
    if expected == 200:
        assert reply.json() == {"document_id": DOC, "status": "DELETED"}
        assert page(env).json()["items"] == []
        with TestClient(production()) as c:
            assert c.delete(PATH, headers=env.headers()).status_code == 404
            assert c.get("/jobs/" + JOB, headers=env.headers()).status_code == 404
    else:
        assert page(env).json()["items"][0]["document_id"] == DOC
    assert calls == [f"https://{host}-e.invalid" + PATH]


@pytest.mark.parametrize("success", [True, False])
def test_management_ui(monkeypatch, success):
    from streamlit.testing.v1 import AppTest

    monkeypatch.setenv("GATEWAY_URL", "https://gateway.invalid")
    sent = []
    live = {"items": [{"document_id": DOC, "classification": "general"}], "has_more": False}

    def exchange(method, url, **options):
        if method == "GET" and url.endswith("/documents"):
            return httpx.Response(200, json=live)
        assert url.endswith(PATH)
        if method == "GET":
            return httpx.Response(200, json={"document_id": DOC, "version": 1, "status": "READY"})
        assert method == "DELETE"
        sent.append(url)
        if not success:
            return httpx.Response(502, json={"error": {"code": "DOCUMENT_DELETE_UNSUPPORTED"}})
        live["items"].clear()
        return httpx.Response(200, json={"document_id": DOC, "status": "DELETED"})

    monkeypatch.setattr(httpx, "request", exchange)
    app = AppTest.from_file(str(Path(__file__).resolve().parents[1] / "ui/pages/admin_documents.py"))
    app.session_state["user"] = dict(user_id="demo", role="admin", department="IT")
    app.session_state["token"] = "test"
    app.run()
    app.toggle[0].set_value(True).run()
    app.selectbox[0].select(DOC).run()
    app.button[0].click().run()
    assert not sent and app.warning
    app.checkbox[0].check()
    app.button[0].click().run()
    assert not app.exception
    assert sent == ["https://gateway.invalid" + PATH]
    if success:
        assert app.success and not app.selectbox
    else:
        assert app.error and not app.success
