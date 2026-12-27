"""Contract cases against the production factory."""
from gateway.tests.test_production import env, keys, ask, upload, QUESTION
import pytest


def test_ops_and_tracking(env, tmp_path, monkeypatch):
    assert ask(env, QUESTION, include_ops=True).status_code == 403
    assert not env.calls
    from hashlib import sha256
    roster = tmp_path / "ops"
    roster.write_text(sha256(b"test-user").hexdigest())
    monkeypatch.setenv("INFRA_READ_SUBS_FILE", str(roster))

    def query():
        return env.client.post("/chat", headers=env.headers(),
                               json={"question": QUESTION, "include_ops": True, "top_k": 20})

    evidence = {
        "tool": "cw_alarms",
        "region": "ap-northeast-2",
        "observed_at": "2026-12-22T08:00:00Z",
        "status": "ok",
    }
    env.patch = {"ops_evidence": [{
        **evidence,
        "resource_id": "internal-alarm-group",
        "unit": "count",
        "data": {"alarm_count": 1, "alarm_names": ["internal-alarm-name"]},
    }]}
    r = query()
    assert r.status_code == 200
    assert r.headers["X-Request-ID"] == env.rid == r.json()["request_id"]
    assert r.json()["ops_evidence"] == [{**evidence, "data": {"alarm_count": 1}}]
    assert env.body["top_k"] == 20
    assert env.client.post("/chat", headers=env.headers("employee"),
        json={"question": QUESTION, "include_ops": True}).status_code == 403

    env.patch = {"ops_evidence": [{"status": "ok"}]}
    assert query().status_code == 502


def test_limits(env):
    assert ask(env, QUESTION, top_k=21).status_code == 422
    assert ask(env, "기밀", attachment="x"*10000).status_code == 200
    assert ask(env, "기밀", attachment="x"*10001).status_code == 422
    assert upload(env, raw=b"%PDF-" + bytes(10*1024*1024)).status_code == 413
    assert upload(env, raw=b"%PDF-broken").status_code == 422


@pytest.mark.parametrize("status", [409, 413, 415, 422, 503])
def test_errors(env, status):
    env.upstream_status = status
    assert upload(env).status_code == status


def test_file_only(env):
    headers = env.headers() | {"Idempotency-Key": "HR_2026-1"}
    r = env.client.post("/documents", headers=headers,
        files={"file": ("sample.pdf", env.pdf, "application/pdf")})
    assert r.status_code == 202 and env.key == "HR_2026-1"
    assert env.client.get("/auth/me", headers=headers).json()["sub"] == "test-user"


def test_approved_context(env):
    assert ask(env, QUESTION, history=[QUESTION]).status_code == 200


def test_pending_and_wrong_id(env, monkeypatch):
    import httpx
    from gateway.tests.test_production import JOB, DOC

    assert upload(env).status_code == 202
    payload = dict(job_id=JOB, document_id=DOC, status="PENDING")
    monkeypatch.setattr(httpx.HTTPTransport, "handle_request",
                        lambda self, req: httpx.Response(200, json=payload))
    path = "/jobs/" + JOB
    assert env.client.get(path, headers=env.headers()).json() == payload
    payload["document_id"] = JOB
    assert env.client.get(path, headers=env.headers()).status_code == 502


def test_employee_and_empty_sources(env):
    r = env.client.post("/chat", headers=env.headers("employee", grade="general"),
                        json={"question": QUESTION})
    assert r.status_code == 200 and r.json()["sources"] == []
    assert env.body["top_k"] == 5 and not env.body["include_ops"]


def test_key_and_type(env):
    files = {"file": ("file.pdf", env.pdf, "text/plain")}
    assert env.client.post("/documents", headers=env.headers(), files=files).status_code == 415
    headers = env.headers() | {"Idempotency-Key": "bad key"}
    assert env.client.post("/documents", headers=headers, files=files).status_code == 422
    assert not env.calls


def test_queued_registration_and_polling(env, monkeypatch):
    import httpx
    from gateway.tests.test_production import JOB, DOC

    payload = dict(job_id=JOB, document_id=DOC, status="QUEUED")

    def exchange(self, request):
        return httpx.Response(202 if request.method == "POST" else 200, json=payload)

    monkeypatch.setattr(httpx.HTTPTransport, "handle_request", exchange)
    receipt = upload(env)
    assert receipt.status_code == 202
    assert receipt.json()["status"] == "QUEUED"
    path = "/jobs/" + JOB
    assert env.client.get(path, headers=env.headers()).json() == payload
    payload["status"] = "SUCCEEDED"
    assert env.client.get(path, headers=env.headers()).json() == payload
    payload["status"] = "UNKNOWN"
    assert env.client.get(path, headers=env.headers()).status_code == 502
