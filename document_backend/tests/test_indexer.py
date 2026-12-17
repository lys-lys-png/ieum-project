import os
from unittest.mock import Mock
import psycopg
import pytest
from tests.test_api import setup
from worker.demo import seed, DOC, JOB
from worker.embedding import E5, MODEL_ID, check_vector
from worker.indexer import index_job


def test_rollback_retry(setup):
    root, _ = setup
    url = os.environ["DATABASE_URL"]
    fake = Mock()
    good = [1.] + [0.] * 383
    fake.passage.side_effect = [good, good[:-1]]
    with pytest.raises(ValueError, match="DIMENSION_MISMATCH"):
        seed(url, root, fake)
    with psycopg.connect(url) as db:
        assert db.execute("SELECT count(*) FROM chunks").fetchone() == (0,)
        assert db.execute("SELECT d.status,j.status FROM documents d JOIN jobs j ON d.id=j.document_id").fetchone() == ("FAILED", "FAILED")
    with pytest.raises(ValueError, match="JOB_NOT_CURRENT"):
        index_job(url, JOB, fake, root, expected_version=2)
    fake.passage.side_effect = [good, good]
    assert seed(url, root, fake) == seed(url, root, fake) == DOC
    assert fake.passage.call_count == 4
    with psycopg.connect(url) as db:
        assert db.execute("SELECT count(*) FROM chunks").fetchone() == (2,)


@pytest.mark.parametrize("x", [0., 2., float("nan"), float("inf")])
def test_invalid_norm(x):
    with pytest.raises(ValueError, match="INVALID_VECTOR"):
        check_vector([x] + [0.] * 383)


@pytest.mark.skipif(not os.getenv("E5_DIR"), reason="Set E5_DIR for real CPU inference")
def test_e5_search(setup):
    root, _ = setup
    url = os.environ["DATABASE_URL"]
    encoder = E5(os.environ["E5_DIR"])
    assert seed(url, root, encoder) == DOC
    v = str(encoder.query("연차 휴가는 어디에서 신청하나요?"))
    with psycopg.connect(url) as db:
        assert db.execute("""
            SELECT count(*) FROM chunks WHERE model_id=%s AND dimensions=384
            AND vector_dims(embedding)=384 AND abs(1 + (embedding <#> embedding))<0.0001
        """, (MODEL_ID,)).fetchone() == (2,)

        def search(dept="HR", classes=None, model=MODEL_ID, dim=384):
            return db.execute("""
                SELECT c.document_id::text || ':v' || c.version::text || ':' || c.chunk_index::text AS chunk_id,
                    c.document_id::text AS doc_id, c.version, c.page, c.content,
                    1 - (c.embedding <=> %s::vector) AS similarity
                FROM chunks c JOIN documents d ON c.document_id=d.id AND c.version=d.version
                WHERE d.status='READY' AND UPPER(d.department)=%s
                  AND d.classification <> 'UNCLASSIFIED' AND d.classification=ANY(%s)
                  AND c.model_id=%s AND c.dimensions=%s
                ORDER BY c.embedding <=> %s::vector ASC LIMIT %s
            """, (v, dept, classes or ["GENERAL"], model, dim, v, 2)).fetchall()

        rows = search()
        print(DOC, [(r[3], r[-1]) for r in rows])
        assert rows[0][:4] == (f"{DOC}:v1:1", str(DOC), 1, 2)
        assert "연차" in rows[0][4]
        assert not search("IT") and not search(classes=["CONFIDENTIAL"])
        assert not search(model="other") and not search(dim=4)
        db.execute("UPDATE documents SET classification='UNCLASSIFIED'")
        assert not search(classes=["UNCLASSIFIED"])

