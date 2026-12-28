"""Index one registered job. All writers lock the job and current document."""
from adapters.storage.s3 import backend, object_key, open_store
from worker.bedrock import Bedrock
from app.services.job_service import failed
import hashlib
import os
from pathlib import Path
from uuid import UUID

import psycopg
from psycopg.rows import dict_row
from worker.chunker import chunk_pdf
from worker.embedding import E5, MODEL_ID, DIMENSIONS, check_vector


def index_job(url, job_id, encoder, root, *, expected_version, lease=None):
    error = None
    with psycopg.connect(url, row_factory=dict_row) as db:
        row = db.execute("""
            SELECT d.*, j.lease_id, j.attempts, j.document_version, j.status AS job_status FROM jobs j
            JOIN documents d ON d.id=j.document_id WHERE j.id=%s
            FOR UPDATE OF j,d
        """, (job_id,)).fetchone()
        if not row or row["version"] != expected_version or row["document_version"] != expected_version or row["status"] == "DELETED":
            raise ValueError("JOB_NOT_CURRENT")
        doc = row["id"]
        if row["status"] == "READY" and row["job_status"] == "SUCCEEDED":
            return doc
        kind = row["backend"]
        if kind != backend() or (kind == "s3") != isinstance(encoder, Bedrock):
            raise ValueError("BACKEND_MISMATCH")
        if lease is not None:
            if lease != row["lease_id"] or row["job_status"] != "PROCESSING":
                raise ValueError("LEASE_LOST")
        elif kind != "local" or row["status"] not in ("PENDING", "FAILED") or row["job_status"] not in ("PENDING", "FAILED"):
            raise ValueError("JOB_NOT_PENDING")
        if lease is None:
            db.execute("UPDATE jobs SET attempts=attempts+1 WHERE id=%s", (job_id,))
        model, dims = (encoder.model, encoder.dimensions) if kind == "s3" else (MODEL_ID, DIMENSIONS)
        try:
            with db.transaction():
                key = object_key(kind, doc, row["source_version"], row["classification"])
                if key != row["storage_key"] or (kind == "s3" and not row["external_approved"]):
                    raise ValueError("INVALID_STORAGE_KEY")
                if kind == "local":
                    data = (Path(root) / key).read_bytes()
                else:
                    data = open_store(kind).get(key, row["object_version"], row["size_bytes"])
                if hashlib.sha256(data).hexdigest() != row["sha256"]:
                    raise ValueError("PDF_HASH_MISMATCH")
                chunks = chunk_pdf(data, document_id=doc, version=expected_version,
                                   department=row["department"], classification=row["classification"])
                if not chunks:
                    raise ValueError("EMPTY_PDF")
                db.execute("DELETE FROM chunks WHERE document_id=%s AND version=%s",
                           (doc, expected_version))
                db.execute("UPDATE documents SET model_id=%s, dimensions=%s WHERE id=%s",
                           (model, dims, doc))
                for chunk in chunks:
                    vector = check_vector(encoder.passage(chunk.content), dims)
                    db.execute("""
                        INSERT INTO chunks(document_id,version,chunk_index,page,content,
                                           model_id,dimensions,embedding)
                        VALUES (%s,%s,%s,%s,%s,%s,%s,%s::vector)
                        ON CONFLICT(document_id,version,chunk_index) DO UPDATE
                        SET page=excluded.page, content=excluded.content,
                            embedding=excluded.embedding, model_id=excluded.model_id,
                            dimensions=excluded.dimensions
                    """, (doc, expected_version, chunk.chunk_index, chunk.page, chunk.content,
                          model, dims, str(vector)))
                db.execute("UPDATE documents SET status='READY' WHERE id=%s", (doc,))
                db.execute("UPDATE jobs SET lease_id=NULL,lease_until=NULL,status='SUCCEEDED' WHERE id=%s", (job_id,))
        except Exception as exc:
            error = exc
            failed(db, row, job_id, exc, lease is not None)
    if error is not None:
        raise error
    return doc


if __name__ == "__main__":
    import sys
    print(index_job(os.environ["DATABASE_URL"], UUID(sys.argv[1]), E5(os.environ["E5_DIR"]),
                    os.getenv("STORAGE_DIR", "storage_data"), expected_version=int(sys.argv[2])))
