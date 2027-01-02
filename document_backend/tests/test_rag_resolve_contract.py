"""Optional local D repository contract test. No RAG service is started."""
import os
from unittest.mock import Mock
from uuid import UUID

import pytest

from adapters.queue.local_queue import claim
from tests.test_api import headers, post, setup
from tests.test_worker import pdf
from worker.indexer import index_job


@pytest.mark.skipif(
    os.getenv("IEUM_RAG_TEST") != "1",
    reason="requires the local D repository on PYTHONPATH",
)
def test_resolve_only_current_general_in_department(setup, monkeypatch):
    from rag.retrieval.repository import VectorRepository

    root, _ = setup
    monkeypatch.setenv("MAX_PDF_BYTES", "10485760")
    url = os.environ["DATABASE_URL"]
    encoder = Mock()
    encoder.passage.return_value = [1.] + [0.] * 383
    repo = VectorRepository(url)
    try:
        results = []
        for classification in ("GENERAL", "CONFIDENTIAL"):
            response = post(pdf("Synthetic first", "Synthetic second"),
                            headers(classification=classification))
            assert response.status_code == 202
            doc, job = (response.json()[key] for key in ("document_id", "job_id"))
            task, version, lease = claim(url, "local")
            assert task == UUID(job)
            index_job(url, task, encoder, root, expected_version=version, lease=lease)
            results.append(doc)
        general, confidential = results
        chunk = f"{general}:v1:0"
        resolved = repo.resolve_chunk(general, 1, 1, chunk, "HR")
        assert resolved is not None
        assert (resolved["doc_id"], resolved["version"], resolved["page"],
                resolved["chunk_id"], resolved["status"],
                resolved["classification"]) == (general, 1, 1, chunk, "READY", "GENERAL")
        assert resolved["excerpt"] == "Synthetic first"
        assert repo.resolve_chunk(general, 1, 1, chunk, "IT") is None
        assert repo.resolve_chunk(general, 2, 1, chunk, "HR") is None
        assert repo.resolve_chunk(general, 1, 2, chunk, "HR") is None
        assert repo.resolve_chunk(confidential, 1, 1, f"{confidential}:v1:0", "HR") is None
    finally:
        repo.close()
