import os
from pathlib import Path

import psycopg
from fastapi import HTTPException
from adapters.storage.s3 import backend, object_key, open_store


def remove(doc, claims):
    kind = backend()
    url = os.environ["DATABASE_URL"]
    with psycopg.connect(url) as db:
        row = db.execute("""SELECT storage_key,object_version,source_version,purged_at FROM documents
                            WHERE id=%s AND owner_id=%s AND department=%s AND classification=%s
                            AND backend=%s FOR UPDATE""",
                         (doc, claims["sub"], claims["department"], claims["classification"], kind)).fetchone()
        if not row:
            raise HTTPException(404, "DOCUMENT_NOT_FOUND")
        key, version, source, purged = row
        db.execute("""UPDATE documents SET status='DELETED',deleted_at=coalesce(deleted_at,now())
                      WHERE id=%s""", (doc,))
        db.execute("DELETE FROM chunks WHERE document_id=%s", (doc,))
    # The tombstone is durable before touching storage. Repeated DELETE retries cleanup.
    if not purged and os.getenv("PURGE_ORIGINAL") == "1":
        try:
            if key != object_key(kind, doc, source, claims["classification"]):
                raise ValueError("INVALID_STORAGE_KEY")
            if kind == "local":
                (Path(os.getenv("STORAGE_DIR", "storage_data")) / key).unlink(missing_ok=True)
            else:
                open_store(kind).delete(key, version)
            with psycopg.connect(url) as db:
                db.execute("UPDATE documents SET purged_at=now() WHERE id=%s", (doc,))
            purged = True
        except Exception:
            raise HTTPException(503, "DELETED_PURGE_PENDING") from None
    return dict(document_id=doc, status="DELETED", original="PURGED" if purged else "RETAINED")
