"""Measure local ingestion using synthetic documents in a disposable schema."""
import os
from time import perf_counter

import psycopg
import pytest

from tests.test_api import setup
from tests.test_process_document import register, states
from tests.test_worker import pdf
from worker.embedding import E5
from worker.main import consume


@pytest.mark.skipif(not os.getenv("E5_DIR"), reason="Requires CPU E5")
def test_cpu_pipeline(setup, monkeypatch):
    monkeypatch.setenv("STORAGE_BACKEND", "local")
    url = os.environ["DATABASE_URL"]
    encoder = E5(os.environ["E5_DIR"])
    samples = [pdf(f"회의실 예약 절차 {i}", "사내 포털에서 신청합니다") for i in range(5)]
    elapsed = []
    for data in samples:
        start = perf_counter()
        doc, job = register(monkeypatch, data)
        assert consume(url, encoder)
        assert states(doc, job) == ("READY", "SUCCEEDED")
        elapsed.append(perf_counter() - start)

    assert not consume(url, encoder)
    with psycopg.connect(url) as db:
        assert db.execute("SELECT count(*) FROM chunks WHERE vector_dims(embedding)=384").fetchone() == (10,)
    print(f"CPU documents={len(samples)} mean_ms={1000 * sum(elapsed) / len(samples):.1f} "
          f"max_ms={1000 * max(elapsed):.1f}")
