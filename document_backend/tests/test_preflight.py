import os
import psycopg
import pytest

from scripts.preflight import check
from scripts.reindex import preview
from tests.test_api import setup
from tests.test_process_document import register, states
from tests.test_worker import pdf
from worker.embedding import E5, MODEL_ID
from worker.main import consume


@pytest.mark.skipif(not os.getenv("E5_DIR"), reason="Requires CPU E5")
def test_cpu_queue_and_preview(setup, monkeypatch):
    monkeypatch.setenv("STORAGE_BACKEND", "local")
    assert check("api")["queue"] == "postgresql"
    assert check("worker")["dimensions"] == 384
    doc, job = register(monkeypatch, pdf("합성 테스트 연차 신청"))
    url = os.environ["DATABASE_URL"]
    assert consume(url, E5(os.environ["E5_DIR"]))
    assert preview(url, doc, 1) == dict(version=1, next_version=2, current_model=MODEL_ID,
                                       current_dimensions=384, affected_chunks=1)
    assert states(doc, job) == ("READY", "SUCCEEDED")
    with psycopg.connect(url) as db:
        assert db.execute("SELECT version,vector_dims(embedding) FROM chunks").fetchall() == [(1,384)]
        assert db.execute("SELECT count(*) FROM jobs").fetchone() == (1,)
