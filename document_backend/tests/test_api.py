import os
import time
from io import BytesIO
from uuid import uuid4

import jwt
import psycopg
import pytest
from fastapi.testclient import TestClient
from pypdf import PdfWriter
from app.main import app
from migrate import migrate

client = TestClient(app)
secret = uuid4().hex


def headers(**extra):
    claims = dict(sub="test", role="admin", department="HR", classification="CONFIDENTIAL",
                  iss="ieum-gateway", aud="document-api", iat=int(time.time()), exp=int(time.time())+60)
    claims.update(extra)
    return {"Authorization": "Bearer " + jwt.encode(claims, secret, algorithm="HS256")}


@pytest.fixture
def setup(tmp_path, monkeypatch):
    url = os.environ["TEST_DATABASE_URL"]
    schema = "test_" + uuid4().hex
    with psycopg.connect(url, autocommit=True) as db:
        db.execute("CREATE EXTENSION IF NOT EXISTS vector")
        db.execute("CREATE SCHEMA " + schema)
        try:
            dsn = psycopg.conninfo.make_conninfo(url, options="-csearch_path="+schema+",public")
            for k,v in dict(DATABASE_URL=dsn, STORAGE_DIR=str(tmp_path), GATEWAY_SECRET=secret,
                            DEPARTMENTS="HR,IT", MAX_PDF_BYTES="1024").items():
                monkeypatch.setenv(k,v)
            migrate(dsn)
            migrate(dsn)
            buf = BytesIO()
            writer = PdfWriter()
            writer.add_blank_page(width=100, height=100)
            writer.write(buf)
            yield tmp_path, buf.getvalue()
        finally:
            db.execute("DROP SCHEMA " + schema + " CASCADE")


def post(data, auth):
    return client.post("/documents", headers=auth, files={"file":("../../evil.pdf", data, "application/pdf")})


def test_upload(setup):
    root, data = setup
    auth = headers() | {"Idempotency-Key":"one"}
    resp = post(data, auth)
    assert resp.status_code == 202, resp.text
    body = resp.json()
    assert (root / (body["document_id"]+".pdf")).read_bytes() == data
    assert post(data, auth).json() == body
    assert post(data+b"\n", auth).status_code == 409
    url = "/jobs/"+body["job_id"]
    assert client.get(url, headers=auth).json() == body
    assert client.get(url, headers=headers(department="IT")).status_code == 404
    with psycopg.connect(os.environ["DATABASE_URL"]) as db:
        assert db.execute("SELECT count(*) FROM documents JOIN jobs ON documents.id=jobs.document_id").fetchone() == (1,)


@pytest.mark.parametrize("claims,code", [(None,401),({"role":"employee"},403),({"exp":1},401),
                                         ({"department":"unknown"},403),({"classification":"bad"},403)])
def test_auth(setup,claims,code):
    root,data = setup
    assert post(data, {} if claims is None else headers(**claims)).status_code == code
    assert not list(root.iterdir())


@pytest.mark.parametrize("data,code", [(b"exe",415),(b"%PDF-fake",422),(b"x"*1025,413)])
def test_invalid(setup,data,code):
    assert post(data,headers()).status_code == code
    assert not list(setup[0].iterdir())

def test_rag_contract(setup, monkeypatch):
    """Exercise the RAG projection with a synthetic vector and a private schema."""
    from worker.chunker import chunk_pdf
    from tests.test_worker import pdf
    from psycopg.rows import dict_row

    monkeypatch.setenv("MAX_PDF_BYTES", "10485760")
    root, _ = setup
    response = post(pdf("", "연차규정"), headers())
    assert response.status_code == 202, response.text
    body = response.json()
    with psycopg.connect(os.environ["DATABASE_URL"], row_factory=dict_row) as db:
        meta = db.execute("""
            SELECT id AS document_id, version, department, classification, storage_key
            FROM documents WHERE id=%s
        """, (body["document_id"],)).fetchone()
        data = (root / meta.pop("storage_key")).read_bytes()
        chunk, = chunk_pdf(data, **meta)
        assert chunk.page == 2
        db.execute("UPDATE documents SET model_id='mock-embed-v1', dimensions=4 WHERE id=%s",
                   (chunk.document_id,))
        db.execute("""
            INSERT INTO chunks(document_id,version,chunk_index,page,content,model_id,dimensions,embedding)
            VALUES (%s,%s,%s,%s,%s,'mock-embed-v1',4,'[1,0,0,0]')
        """, (chunk.document_id, chunk.version, chunk.chunk_index, chunk.page, chunk.content))

        def search(dept):
            vector = "[1,0,0,0]"
            return db.execute("""
                SELECT
                c.document_id::text || ':v' || c.version::text || ':' || c.chunk_index::text AS chunk_id,
                c.document_id::text AS doc_id,
                c.version,
                c.page,
                c.content,
                1 - (c.embedding <=> %s::vector) AS similarity
            FROM chunks c
            JOIN documents d
              ON c.document_id = d.id AND c.version = d.version
            WHERE d.status = 'READY'
              AND (d.department = %s OR %s = TRUE)
              AND d.classification = ANY(%s)
              AND c.model_id = %s
              AND c.dimensions = %s
            ORDER BY c.embedding <=> %s::vector ASC
            LIMIT %s;
            """, (vector, dept, False, ["CONFIDENTIAL"], "mock-embed-v1", 4, vector, 5)).fetchall()

        assert search("HR") == []
        db.execute("UPDATE documents SET status='READY' WHERE id=%s", (chunk.document_id,))
        assert search("IT") == []
        assert search("HR") == [chunk.as_source() | {"similarity": 1.0}]
