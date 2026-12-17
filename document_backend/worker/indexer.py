"""Index one registered job. All writers lock the job and current document."""
import hashlib
import os
from pathlib import Path
from uuid import UUID

import psycopg
from psycopg.rows import dict_row
from worker.chunker import chunk_pdf
from worker.embedding import E5, MODEL_ID, DIMENSIONS, check_vector


def index_job(url, job_id, encoder, root, *, expected_version):
    error = None
    with psycopg.connect(url, row_factory=dict_row) as db:
        row = db.execute("""
            SELECT d.*, j.status AS job_status FROM jobs j
            JOIN documents d ON d.id=j.document_id WHERE j.id=%s
            FOR UPDATE OF j,d
        """, (job_id,)).fetchone()
        if not row or row["version"] != expected_version or row["status"] == "DELETED":
            raise ValueError("JOB_NOT_CURRENT")
        doc = row["id"]
        if row["status"] == "READY" and row["job_status"] == "SUCCEEDED":
            return doc
        if row["status"] not in ("PENDING", "FAILED") or row["job_status"] not in ("PENDING", "FAILED"):
            raise ValueError("JOB_NOT_PENDING")
        try:
            with db.transaction():
                if row["storage_key"] != f"{doc}.pdf":
                    raise ValueError("INVALID_STORAGE_KEY")
                data = (Path(root) / row["storage_key"]).read_bytes()
                if hashlib.sha256(data).hexdigest() != row["sha256"]:
                    raise ValueError("PDF_HASH_MISMATCH")
                chunks = chunk_pdf(data, document_id=doc, version=expected_version,
                                   department=row["department"], classification=row["classification"])
                if not chunks:
                    raise ValueError("EMPTY_PDF")
                db.execute("DELETE FROM chunks WHERE document_id=%s AND version=%s",
                           (doc, expected_version))
                db.execute("UPDATE documents SET model_id=%s, dimensions=%s WHERE id=%s",
                           (MODEL_ID, DIMENSIONS, doc))
                for chunk in chunks:
                    vector = check_vector(encoder.passage(chunk.content))
                    db.execute("""
                        INSERT INTO chunks(document_id,version,chunk_index,page,content,
                                           model_id,dimensions,embedding)
                        VALUES (%s,%s,%s,%s,%s,%s,%s,%s::vector)
                        ON CONFLICT(document_id,version,chunk_index) DO UPDATE
                        SET page=excluded.page, content=excluded.content,
                            embedding=excluded.embedding, model_id=excluded.model_id,
                            dimensions=excluded.dimensions
                    """, (doc, expected_version, chunk.chunk_index, chunk.page, chunk.content,
                          MODEL_ID, DIMENSIONS, str(vector)))
                db.execute("UPDATE documents SET status='READY' WHERE id=%s", (doc,))
                db.execute("UPDATE jobs SET status='SUCCEEDED' WHERE id=%s", (job_id,))
        except Exception as exc:
            error = exc
            db.execute("UPDATE documents SET status='FAILED' WHERE id=%s", (doc,))
            db.execute("UPDATE jobs SET status='FAILED' WHERE id=%s", (job_id,))
    if error is not None:
        raise error
    return doc


if __name__ == "__main__":
    import sys
    print(index_job(os.environ["DATABASE_URL"], UUID(sys.argv[1]), E5(os.environ["E5_DIR"]),
                    os.getenv("STORAGE_DIR", "storage_data"), expected_version=int(sys.argv[2])))
