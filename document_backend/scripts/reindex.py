"""Schedule a new index version over the immutable original PDF."""
import argparse
import os
from uuid import UUID, uuid4

import psycopg
from adapters.storage.s3 import backend


def schedule(url, doc, expected):
    kind = backend()
    with psycopg.connect(url) as db:
        row = db.execute("""SELECT owner_id FROM documents WHERE id=%s AND version=%s
                            AND backend=%s AND status IN ('READY','FAILED') FOR UPDATE""",
                         (doc, expected, kind)).fetchone()
        if not row:
            raise ValueError("NOT_CURRENT_OR_NOT_REINDEXABLE")
        job = uuid4()
        db.execute("DELETE FROM chunks WHERE document_id=%s", (doc,))
        db.execute("""UPDATE documents SET version=version+1,status='PENDING',
                      model_id=NULL,dimensions=NULL WHERE id=%s""", (doc,))
        db.execute("""INSERT INTO jobs(id,document_id,document_version,requester,idempotency_key,status)
                      VALUES (%s,%s,%s,%s,%s,%s)""",
                   (job, doc, expected+1, row[0], f"reindex:{job}",
                    "PENDING" if kind == "s3" else "QUEUED"))
    return job


def preview(url, doc, expected):
    with psycopg.connect(url) as db:
        db.execute("SET TRANSACTION READ ONLY")
        row = db.execute("""
            SELECT model_id, dimensions, (SELECT count(*) FROM chunks WHERE document_id=d.id)
            FROM documents d WHERE id=%s AND version=%s AND backend=%s
            AND status IN ('READY','FAILED')
        """, (doc, expected, backend())).fetchone()
        if not row:
            raise ValueError("NOT_CURRENT_OR_NOT_REINDEXABLE")
        return dict(version=expected, next_version=expected+1, current_model=row[0],
                    current_dimensions=row[1], affected_chunks=row[2])


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("document_id", type=UUID)
    parser.add_argument("--version", type=int, required=True)
    parser.add_argument("--dry-run", action="store_true")
    args = parser.parse_args()
    action = preview if args.dry_run else schedule
    print(action(os.environ["DATABASE_URL"], args.document_id, args.version))
