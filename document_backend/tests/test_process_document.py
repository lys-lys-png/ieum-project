import os
from uuid import UUID, uuid4

import pytest

from tests.test_api import client, headers, post, setup
from tests.test_worker import pdf
from worker.process_document import process_document


def register(monkeypatch, data):
    monkeypatch.setenv("MAX_PDF_BYTES", "10485760")
    response = post(data, headers())
    assert response.status_code == 202
    result = response.json()
    return result["document_id"], result["job_id"]


def states(doc, job):
    return tuple(client.get(path, headers=headers()).json()["status"]
                 for path in (f"/documents/{doc}", f"/jobs/{job}"))


def test_status_access(setup, monkeypatch):
    doc, job = register(monkeypatch, pdf("문서"))
    assert states(doc, job) == ("PENDING", "PENDING")
    for path in (f"/documents/{doc}", f"/jobs/{job}"):
        for change in (dict(sub="other"), dict(department="IT"), dict(classification="GENERAL")):
            assert client.get(path, headers=headers(**change)).status_code == 404
        assert client.get(path, headers=headers(role="employee")).status_code == 403
        assert client.get(path).status_code == 401
        assert client.get(path.rsplit("/", 1)[0]+"/"+str(uuid4()), headers=headers()).status_code == 404


def test_scan_failed(setup, monkeypatch):
    doc, job = register(monkeypatch, pdf(None))
    with pytest.raises(ValueError, match="OCR_REQUIRED"):
        process_document(UUID(job), 1)
    assert states(doc, job) == ("FAILED", "FAILED")


def test_missing_model(setup, monkeypatch):
    doc, job = register(monkeypatch, pdf("본문"))
    monkeypatch.setenv("E5_DIR", str(setup[0]))
    with pytest.raises(FileNotFoundError):
        process_document(UUID(job), 1)
    assert states(doc, job) == ("FAILED", "FAILED")


@pytest.mark.skipif(not os.getenv("E5_DIR"), reason="Requires local E5")
def test_real_upload(setup, monkeypatch):
    doc, job = register(monkeypatch, pdf("회의실예약", "연차휴가는사내포털에서신청합니다"))
    assert process_document(UUID(job), 1) == UUID(doc)
    assert states(doc, job) == ("READY", "SUCCEEDED")
    assert process_document(UUID(job), 1) == UUID(doc)


@pytest.mark.skipif(not os.getenv("IEUM_RAG_TEST"), reason="Requires role/d-ai-rag and local E5")
def test_d_repository_and_mock(setup, monkeypatch):
    from rag.retrieval.repository import VectorRepository
    from rag.providers.prompt import build_user_prompt, SYSTEM_PROMPT
    from rag.providers.llm import MockLLMProvider
    from worker.embedding import E5, MODEL_ID
    doc, job = register(monkeypatch, pdf("회의실예약", "연차휴가는사내포털에서신청합니다"))
    encoder = E5(os.environ["E5_DIR"])
    repo = VectorRepository(os.environ["DATABASE_URL"])
    question = "연차 휴가는 어디에서 신청하나요?"
    vector = encoder.query(question)

    def search(dept):
        return repo.search_chunks(vector, dept, ["CONFIDENTIAL"], MODEL_ID, 384, 1)

    try:
        assert not search("HR")
        process_document(UUID(job), 1, encoder=encoder)
        assert not search("IT")
        rows = search("HR")
        assert rows[0]["chunk_id"] == f"{doc}:v1:1" and rows[0]["page"] == 2
        answer = MockLLMProvider().generate(SYSTEM_PROMPT, build_user_prompt(question, rows))
        assert doc in answer and "사내포털" in answer
    finally:
        repo.close()
