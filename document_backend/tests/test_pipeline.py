import json
import os
from io import BytesIO
from unittest.mock import Mock

import boto3
import psycopg
import pytest
from moto import mock_aws

from adapters.queue.local_queue import claim
from adapters.queue.sqs import Queue, dispatch
from adapters.storage.s3 import Store
from tests.test_api import setup, headers, post
from tests.test_worker import pdf
from worker.bedrock import Bedrock
from worker.embedding import E5
from worker.main import consume


@pytest.fixture
def services(setup, monkeypatch):
    for k, v in dict(AWS_REGION="us-east-1", S3_BUCKET="approved-docs", MINIO_BUCKET="internal-docs",
                     MINIO_ENDPOINT="https://minio.test", MINIO_ACCESS_KEY="test", MINIO_SECRET_KEY="test",
                     MOTO_S3_CUSTOM_ENDPOINTS="https://minio.test", MAX_PDF_BYTES="10485760",
                     BEDROCK_EMBEDDING_MODEL_ID=Bedrock.model).items():
        monkeypatch.setenv(k, v)
    with mock_aws():
        s3 = boto3.client("s3", region_name="us-east-1")
        for bucket in ("approved-docs", "internal-docs"):
            s3.create_bucket(Bucket=bucket)
        sqs = boto3.client("sqs", region_name="us-east-1")
        monkeypatch.setenv("SQS_QUEUE_URL", sqs.create_queue(QueueName="ingest")["QueueUrl"])
        yield os.environ["DATABASE_URL"], s3


def state(url):
    with psycopg.connect(url) as db:
        return db.execute("""SELECT d.status,j.status,d.dimensions FROM jobs j
                             JOIN documents d ON d.id=j.document_id""").fetchone()


def test_internal(services, monkeypatch):
    url, s3 = services
    monkeypatch.setenv("STORAGE_BACKEND", "minio")
    response = post(pdf("내부 문서"), headers())
    assert response.json()["status"] == "QUEUED"
    assert s3.list_objects_v2(Bucket="internal-docs", Prefix="minio/confidential/")["KeyCount"] == 1
    assert claim(url, "minio")
    assert not claim(url, "minio")
    assert state(url) == ("PROCESSING", "PROCESSING", None)
    with psycopg.connect(url) as db:
        db.execute("UPDATE jobs SET lease_until=now()-interval '1 minute'")
    encoder = E5(os.environ["E5_DIR"]) if os.getenv("E5_DIR") else Mock()
    if isinstance(encoder, Mock):
        encoder.passage.return_value = [1.] + [0.] * 383
    assert consume(url, encoder)
    assert state(url) == ("READY", "SUCCEEDED", 384)
    assert not consume(url, encoder)
    assert s3.list_objects_v2(Bucket="approved-docs")["KeyCount"] == 0


def test_cleanup(services, monkeypatch):
    url, s3 = services
    monkeypatch.setenv("STORAGE_BACKEND", "s3")
    with psycopg.connect(url) as db:
        db.execute("ALTER TABLE jobs ADD CHECK(false)")
    assert post(pdf("test"), headers(classification="GENERAL", external_approved=True)).status_code == 503
    assert not state(url)
    assert s3.list_objects_v2(Bucket="approved-docs")["KeyCount"] == 0


def test_cloud(services, monkeypatch):
    url, s3 = services
    monkeypatch.setenv("STORAGE_BACKEND", "s3")
    data = pdf("approved")
    assert post(data, headers(external_approved=True)).status_code == 403
    assert post(data, headers(classification="GENERAL")).status_code == 403
    auth = headers(classification="GENERAL", external_approved=True) | {"Idempotency-Key": "cloud"}
    with monkeypatch.context() as patch:
        patch.setenv("SQS_QUEUE_URL", os.environ["SQS_QUEUE_URL"]+"missing")
        assert post(data, auth).json()["status"] == "PENDING"
    with psycopg.connect(url) as db:
        db.execute("UPDATE jobs SET dispatch_after=now()")
    assert dispatch(url)
    assert not dispatch(url)
    body = post(data, auth).json()
    assert body["status"] == "QUEUED"
    queue = Queue()
    msg = queue.receive()
    assert json.loads(msg["Body"]) == dict(document_id=body["document_id"], job_id=body["job_id"], version=1)
    queue.receive = Mock(return_value=msg)
    real_delete = queue.delete
    queue.delete = Mock()
    encoder = Bedrock()
    encoder.client = Mock()
    encoder.client.invoke_model.side_effect = TimeoutError("unavailable")
    with pytest.raises(TimeoutError):
        consume(url, encoder, queue)
    assert state(url) == ("PENDING", "QUEUED", None)
    queue.delete.assert_not_called()
    with psycopg.connect(url) as db:
        db.execute("UPDATE jobs SET retry_at=now()")

    def ack(receipt):
        assert state(url) == ("READY", "SUCCEEDED", 1024)
        real_delete(receipt)

    queue.delete.side_effect = ack
    encoder.client.invoke_model.side_effect = None
    encoder.client.invoke_model.return_value = {"body": BytesIO(json.dumps(
        {"embedding": [1.] + [0.] * 1023}).encode())}
    assert consume(url, encoder, queue)
    queue.delete.assert_called_once()
    queue.delete.side_effect = None
    assert consume(url, encoder, queue)
    assert encoder.client.invoke_model.call_count == 2
