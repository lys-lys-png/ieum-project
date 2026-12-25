from pathlib import Path

import httpx
import pymupdf
import pytest
from fastapi import HTTPException
from streamlit.testing.v1 import AppTest

from gateway.dlp import inspect_pdf


def test_attachment_blocked():
    with pymupdf.open() as pdf:
        pdf.new_page().insert_text((72, 72), "Approved text")
        pdf.embfile_add("extra.txt", b"fixture")
        raw = pdf.tobytes()
    with pytest.raises(HTTPException) as error:
        inspect_pdf(raw)
    assert error.value.status_code == 422


def test_poll_is_bounded(monkeypatch):
    calls = []

    def response(method, url, **kwargs):
        calls.append(url)
        return httpx.Response(200, json={"status": "PROCESSING"})

    monkeypatch.setenv("GATEWAY_URL", "https://gateway.invalid")
    monkeypatch.setattr(httpx, "request", response)
    app = AppTest.from_file(str(Path(__file__).resolve().parents[1] / "ui/pages/admin_documents.py"))
    app.session_state.user = dict(user_id="test", role="admin", department="IT")
    app.session_state.job = dict(job_id="job", document_id="doc")
    app.session_state.poll = dict(id="job", count=19, done=False)
    app.run().run()
    assert not app.exception and len(calls) == 1
    next(b for b in app.button if b.label == "처리 상태 새로고침").click().run()
    assert not app.exception and len(calls) == 2
