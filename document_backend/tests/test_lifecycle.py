import json
import os
from io import BytesIO
from unittest.mock import Mock

import psycopg
import pytest

from adapters.queue.sqs import Queue, dispatch
from scripts.reindex import schedule
from tests.test_api import setup, headers, post, client
from tests.test_pipeline import services
from tests.test_worker import pdf
from worker.bedrock import Bedrock
from worker.main import consume


def visible(url, dims):
    vec = str([1.] + [0.] * (dims-1))
    with psycopg.connect(url) as db:
        return db.execute("""SELECT c.version,c.page FROM chunks c JOIN documents d
                             ON c.document_id=d.id AND c.version=d.version
                             WHERE d.status='READY' AND c.model_id=d.model_id AND c.dimensions=%s
                             ORDER BY c.embedding <=> %s::vector""", (dims, vec)).fetchall()


@pytest.mark.parametrize("kind", ["s3", "minio"])
def test_cycle(services, monkeypatch, kind):
    url, s3 = services
    cloud = kind == "s3"
    monkeypatch.setenv("STORAGE_BACKEND", kind)
    monkeypatch.setenv("PURGE_ORIGINAL", "1")
    auth = headers(classification="GENERAL", external_approved=True) if cloud else headers()
    auth["Idempotency-Key"] = "upload"
    data = pdf("lifecycle")
    doc = post(data, auth).json()["document_id"]
    path = "/documents/" + doc
    queue = Queue() if cloud else None
    dims = 1024 if cloud else 384
    encoder = Bedrock() if cloud else Mock()
    vector = [1.] + [0.] * (dims-1)
    if cloud:
        encoder.client = Mock()
        encoder.client.invoke_model.side_effect = lambda **kw: {
            "body": BytesIO(json.dumps({"embedding": vector}).encode())}
    else:
        encoder.passage.return_value = vector
    assert consume(url, encoder, queue)
    assert visible(url, dims) == [(1, 1)]
    schedule(url, doc, 1)
    with pytest.raises(ValueError):
        schedule(url, doc, 1)
    assert not visible(url, dims)
    if cloud:
        assert dispatch(url)
    assert consume(url, encoder, queue)
    assert visible(url, dims) == [(2, 1)]
    assert client.delete(path, headers=headers(sub="other")).status_code == 404
    assert client.delete(path, headers=auth).json()["original"] == "PURGED"
    assert client.delete(path, headers=auth).status_code == 200
    assert client.get(path, headers=auth).status_code == 404
    assert not visible(url, dims)
    assert post(data, auth).status_code == 409
    bucket = "approved-docs" if cloud else "internal-docs"
    assert s3.list_objects_v2(Bucket=bucket)["KeyCount"] == 0
    with psycopg.connect(url) as db:
        assert db.execute("SELECT count(*) FROM chunks").fetchone() == (0,)


def test_attempt_limit(services, monkeypatch):
    url, _ = services
    monkeypatch.setenv("STORAGE_BACKEND", "minio")
    monkeypatch.setenv("WORKER_MAX_ATTEMPTS", "2")
    body = post(pdf("retry"), headers()).json()
    encoder = Mock()
    encoder.passage.side_effect = TimeoutError()
    for _ in range(2):
        with pytest.raises(TimeoutError):
            consume(url, encoder)
        with psycopg.connect(url) as db:
            db.execute("UPDATE jobs SET retry_at=now() WHERE status='QUEUED'")
    assert not consume(url, encoder)
    job = client.get("/jobs/"+body["job_id"], headers=headers()).json()
    assert (job["status"], job["attempts"], job["last_error"]) == ("FAILED", 2, "TEMPORARY_IO")
    assert client.delete("/documents/"+body["document_id"], headers=headers()).json()["original"] == "RETAINED"


def test_scan_is_terminal(services, monkeypatch):
    url, _ = services
    monkeypatch.setenv("STORAGE_BACKEND", "minio")
    post(pdf(None), headers())
    with pytest.raises(ValueError, match="OCR_REQUIRED"):
        consume(url, Mock())
    assert not consume(url, Mock())
    with psycopg.connect(url) as db:
        assert db.execute("SELECT status,attempts,last_error FROM jobs").fetchone() == (
            "FAILED", 1, "OCR_REQUIRED")
