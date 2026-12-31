import os

import psycopg

from adapters.queue.local_queue import claim
from scripts.job_metrics import snapshot
from tests.test_api import setup, headers, post


def test_metrics_follow_worker_claims(setup, monkeypatch):
    monkeypatch.setenv("STORAGE_BACKEND", "local")
    _, pdf = setup
    url = os.environ["DATABASE_URL"]
    first = post(pdf, headers() | {"Idempotency-Key": "metrics-a"})
    second = post(pdf, headers() | {"Idempotency-Key": "metrics-b"})
    assert first.status_code == second.status_code == 202
    assert 'document_jobs_waiting 2\n' in snapshot(url)
    job, _, _ = claim(url, "local")
    assert 'document_jobs{status="PROCESSING"} 1\n' in snapshot(url)
    with psycopg.connect(url) as db:
        db.execute("UPDATE jobs SET status='QUEUED',lease_id=NULL WHERE id=%s", (job,))
    # Both jobs are eligible. The retried job retains its original creation order.
    retried, _, _ = claim(url, "local")
    assert retried == job
    with psycopg.connect(url) as db:
        db.execute("UPDATE jobs SET status='SUCCEEDED',lease_id=NULL WHERE id=%s", (job,))
    other, _, _ = claim(url, "local")
    with psycopg.connect(url) as db:
        db.execute("UPDATE jobs SET status='FAILED',lease_id=NULL WHERE id=%s", (other,))
    metrics = snapshot(url)
    assert 'document_jobs{status="SUCCEEDED"} 1\n' in metrics
    assert 'document_jobs{status="FAILED"} 1\n' in metrics
    assert 'document_jobs_waiting 0\n' in metrics
    assert 'document_job_retries 1\n' in metrics
    assert 'document_measured_attempts 3\n' in metrics
    seconds = next(line.split()[1] for line in metrics.splitlines()
                   if line.startswith("document_processing_seconds "))
    assert float(seconds) > 0
