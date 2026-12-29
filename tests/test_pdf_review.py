"""Synthetic files, local Gateway and Streamlit. No AWS or real Document API."""
from hashlib import sha256
from pathlib import Path
from types import SimpleNamespace

import httpx
import jwt
import pymupdf
import pytest
from streamlit.testing.v1 import AppTest

from gateway.tests.test_production import env, keys  # noqa: F401
from gateway.router import Downstream


def pdf(*texts):
    with pymupdf.open() as doc:
        doc.set_metadata({"subject": "hidden@example.org"})
        for text in texts:
            page = doc.new_page()
            if text:
                page.insert_text((40, 60), text, fontname="korea")
        return doc.tobytes()


def send(env, raw, clearance="confidential", action=None, ticket=None,
         key="job-a", grade="general", role="admin"):
    fields = {"classification": grade}
    if action:
        fields.update(action=action, confirmation=ticket or "")
    return env.client.post(
        "/documents", data=fields,
        headers=env.headers(role=role, grade=clearance) | {"Idempotency-Key": key},
        files={"file": ("a.pdf", raw, "application/pdf")},
    )


@pytest.mark.parametrize("clearance", ["general", "confidential"])
def test_contacts(env, clearance, monkeypatch):
    raw = pdf("안내 연락처 010-1234-5678 staff@example.org", "유지할 내용")
    sent = []
    old = Downstream.register

    def record(self, user, route, grade, content, key):
        sent.append(content)
        return old(self, user, route, grade, content, key)

    monkeypatch.setattr(Downstream, "register", record)
    first = send(env, raw, clearance)
    assert first.status_code == 409 and not env.calls
    data = first.json()
    assert data["can_confidential"] == (clearance == "confidential")
    assert data["phone_count"] == 1 and data["email_count"] == 1
    assert "staff@" not in first.text and "010-1234" not in first.text
    result = send(env, raw, clearance, "redact", data["confirmation"])
    assert result.status_code == 202 and result.json()["classification"] == "general"
    assert not result.json()["external_approved"]
    assert env.calls == [("internal-e.invalid", "/documents")]
    assert len(sent) == 1 and sha256(sent[0]).digest() != sha256(raw).digest()
    with pymupdf.open(stream=sent[0], filetype="pdf") as doc:
        assert not doc.metadata.get("subject")
        assert len(doc) == 2 and "유지할 내용" in doc[1].get_text()
        text = doc[0].get_text()
        assert "[PHONE]" in text and "[EMAIL]" in text
        assert "010-" not in text and "staff@" not in text


@pytest.mark.parametrize("text", ["기밀 자료", "000000-0000000", "\ufffd"])
def test_mixed_or_unreadable(env, text):
    raw = pdf("name@example.org", text)
    data = send(env, raw).json()
    assert data["type"] == "restricted" and data["can_confidential"]
    assert send(env, raw, action="redact", ticket=data["confirmation"]).status_code == 403
    assert not env.calls
    res = send(env, raw, action="confidential", ticket=data["confirmation"])
    assert res.status_code == 202 and res.json()["classification"] == "confidential"
    assert env.calls == [("internal-e.invalid", "/documents")]


def test_deny_and_binding(env):
    raw = pdf("010-1234-5678")
    ticket = send(env, raw, "general").json()["confirmation"]
    assert send(env, raw, "general", "confidential", ticket).status_code == 403
    assert send(env, raw, "general", "redact", ticket, key="job-b").status_code == 409
    assert send(env, pdf("010-3333-4444"), "general", "redact", ticket).status_code == 409
    assert send(env, raw, "general", "redact", "bad").status_code == 409
    assert send(env, raw, action="redact").status_code == 422
    assert send(env, raw, role="employee").status_code == 403
    assert send(env, pdf("010-1234-5678", "password=fake")).status_code == 403
    assert not env.calls


@pytest.mark.parametrize("level,kind,expected", [
    ("general", "contacts", ["마스킹 후 일반 등록", "취소"]),
    ("confidential", "contacts", ["마스킹 후 일반 등록", "기밀 문서로 등록", "취소"]),
    ("general", "restricted", ["취소"]),
    ("confidential", "restricted", ["기밀 문서로 등록", "취소"]),
])
def test_choices(monkeypatch, level, kind, expected):
    posts = []

    def review(method, url, **kw):
        if method == "GET":
            return httpx.Response(200, json={"status": "QUEUED"})
        posts.append(kw["data"])
        if "action" in kw["data"]:
            return httpx.Response(202, json={
                "document_id": "doc", "job_id": "job", "status": "QUEUED",
                "classification": "general" if kw["data"]["action"] == "redact" else "confidential",
            })
        return httpx.Response(409, json={
            "code": "CONFIRM_REQUIRED", "type": kind, "confirmation": "ticket",
            "can_confidential": level == "confidential", "phone_count": 1, "email_count": 0,
        })

    monkeypatch.setenv("GATEWAY_URL", "https://gateway.invalid")
    monkeypatch.setattr(httpx, "request", review)
    app = AppTest.from_file(str(Path(__file__).resolve().parents[1] / "ui/pages/admin_documents.py"))
    app.session_state.user = dict(user_id="u", role="admin", department="IT", clearance=level)
    app.run()
    app.radio[0].set_value("general")
    app.file_uploader[0].upload("a.pdf", pdf("010-1234-5678"), "application/pdf").run()
    app.button[0].click().run()
    assert not app.exception and [b.label for b in app.button] == expected
    app.button[-1].click().run()
    assert not app.exception and len(posts) == 1 and app.button[0].label == "문서 등록"

    if len(expected) > 1:
        app.button[0].click().run()
        app.button[0].click().run()
        assert not app.exception and len(posts) == 3
        assert posts[-1]["confirmation"] == "ticket"
        assert posts[-1]["action"] == ("redact" if kind == "contacts" else "confidential")
        assert app.session_state["job"]["job_id"] == "job"


def test_no_downgrade_and_existing_unclassified_flow(env):
    raw = pdf("기밀", "contact@example.org")
    initial = send(env, raw, "general")
    assert initial.status_code == 409 and initial.json()["type"] == "restricted"
    assert initial.json()["can_confidential"] is False
    for action in ("redact", "confidential"):
        assert send(env, raw, "general", action, initial.json()["confirmation"]).status_code == 403
    assert not env.calls
    original = send(env, raw, grade="unclassified")
    assert original.status_code == 202 and original.json()["classification"] == "confidential"


def test_expired_review_and_change_of_user(env, keys):
    raw = pdf("review@example.org")
    ticket = send(env, raw).json()["confirmation"]
    other = env.client.post(
        "/documents", headers=env.headers(sub="another-user") | {"Idempotency-Key": "job-a"},
        data={"classification": "general", "action": "redact", "confirmation": ticket},
        files={"file": ("a.pdf", raw, "application/pdf")},
    )
    assert other.status_code == 409 and other.json()["error"]["code"] == "PDF_REVIEW_EXPIRED"
    claims = jwt.decode(ticket, keys[1].public_key(), algorithms=["RS256"],
                        audience="ieum:pdf-review")
    assert claims["exp"] - claims["iat"] == 300
    expired = jwt.encode(claims | {"exp": 1}, keys[1], algorithm="RS256")
    denied = send(env, raw, action="redact", ticket=expired)
    assert denied.status_code == 409 and not env.calls


def test_redaction_error_never_falls_back_to_original(env):
    with pymupdf.open() as doc:
        page = doc.new_page(width=615, height=1400)
        page.insert_text((20, 30), "a@example.org\n" + "dense line\n" * 80)
        raw = doc.tobytes()
    review = send(env, raw).json()
    blocked = send(env, raw, action="redact", ticket=review["confirmation"])
    assert blocked.status_code == 422
    assert blocked.json()["error"]["code"] == "PDF_REDACTION_FAILED"
    assert not env.calls


@pytest.mark.parametrize("approved", [False, True])
def test_only_final_bytes_can_be_approved(env, tmp_path, approved):
    from fastapi.testclient import TestClient
    from gateway.dlp import scan_pdf
    from gateway.main import production

    raw = pdf("고객지원 02-123-4567 메일 help@example.org")
    _, masked = scan_pdf(raw, "redact")
    content = masked if approved else raw
    (tmp_path / "pdfs").write_text(sha256(content).hexdigest())
    with TestClient(production()) as client:
        caller = SimpleNamespace(client=client, headers=env.headers)
        ticket = send(caller, raw).json()["confirmation"]
        assert not env.calls
        result = send(caller, raw, action="redact", ticket=ticket)
        assert result.status_code == 202, result.text
        assert result.json()["external_approved"] is approved
    host = "external-e.invalid" if approved else "internal-e.invalid"
    assert env.calls == [(host, "/documents")]


def test_blank_page_keeps_general_document_intact(env, monkeypatch):
    raw = pdf("안내", "", "국내 출장비 규정")
    sent = []
    register = Downstream.register

    def record(self, user, route, grade, content, key):
        sent.append(content)
        return register(self, user, route, grade, content, key)

    monkeypatch.setattr(Downstream, "register", record)
    result = send(env, raw, "general")
    assert result.status_code == 202
    assert result.json()["classification"] == "general"
    assert not result.json()["external_approved"]
    assert sent == [raw]


def test_blank_page_survives_contact_redaction():
    from gateway.dlp import scan_pdf

    raw = pdf("staff@example.org", "", "출장 규정")
    report, masked = scan_pdf(raw, "redact")
    assert report["kind"] == "contacts"
    with pymupdf.open(stream=masked, filetype="pdf") as doc:
        assert len(doc) == 3 and not doc[1].get_text()
        assert "[EMAIL]" in doc[0].get_text() and "출장 규정" in doc[2].get_text()


@pytest.mark.parametrize("kind", ["image", "drawing", "annotation", "all-blank"])
def test_unreadable_pages_still_require_review(env, kind):
    with pymupdf.open() as doc:
        if kind != "all-blank":
            doc.new_page().insert_text((30, 40), "intro")
        page = doc.new_page()
        if kind == "image":
            image = pymupdf.Pixmap(pymupdf.csRGB, (0, 0, 8, 8), False)
            image.clear_with(120)
            page.insert_image((10, 10, 100, 100), pixmap=image)
        elif kind == "drawing":
            page.draw_line((10, 10), (100, 100))
        elif kind == "annotation":
            page.add_text_annot((10, 10), "not blank")
        raw = doc.tobytes()
    result = send(env, raw, "general")
    assert result.status_code == 409 and result.json()["type"] == "restricted"
    assert not env.calls


def test_blank_page_does_not_end_inspection(env):
    result = send(env, pdf("안내", "", "기밀 자료"), "general")
    assert result.status_code == 409 and result.json()["type"] == "restricted"
    assert not env.calls


def test_empty_content_stream_is_blank(env):
    with pymupdf.open(stream=pdf("intro", "", "last"), filetype="pdf") as doc:
        stream = doc.get_new_xref()
        doc.update_object(stream, "<<>>")
        doc.update_stream(stream, b"")
        doc[1].set_contents(stream)
        raw = doc.tobytes()
    assert send(env, raw, "general").status_code == 202


def test_demo_approvals_are_exact(env, monkeypatch):
    from fastapi.testclient import TestClient
    from gateway.main import production

    demo = Path(__file__).resolve().parents[1] / "demo" / "hr"
    questions = (demo / "questions.txt").read_text(encoding="utf-8").splitlines()
    pdfs = sorted(demo.glob("*.pdf"))
    assert len(questions) == len(pdfs) == 3
    for kind, values in (("questions", [q.encode() for q in questions]),
                         ("pdfs", [p.read_bytes() for p in pdfs])):
        path = demo / "approvals" / (kind + ".sha256")
        assert path.read_text().splitlines() == [sha256(v).hexdigest() for v in values]
        monkeypatch.setenv("APPROVED_" + kind.upper() + "_FILE", str(path))
    with TestClient(production()) as client:
        caller = SimpleNamespace(client=client, headers=env.headers)
        for question in questions:
            result = client.post("/chat", headers=env.headers("employee", "HR", "general"),
                                 json={"question": question})
            assert result.status_code == 200
        assert env.calls == [("external-d.invalid", "/chat")] * 3
        # The third fixture contains ReportLab's empty second page.
        result = send(caller, pdfs[2].read_bytes(), "general")
        assert result.status_code == 202 and result.json()["external_approved"]
        assert env.calls[-1] == ("external-e.invalid", "/documents")
