import logging
from adapters.storage.s3 import backend, object_key, open_store
from adapters.queue.sqs import dispatch
import hashlib
import os
from io import BytesIO
from uuid import uuid4

import psycopg
from fastapi import HTTPException
from pypdf import PdfReader
from adapters.storage.local import save


def register(file, claims, key):
    limit = int(os.getenv("MAX_PDF_BYTES", "10485760"))
    data = file.file.read(limit + 1)
    if len(data) > limit:
        raise HTTPException(413, "PDF_TOO_LARGE")
    if file.content_type != "application/pdf" or not data.startswith(b"%PDF-"):
        raise HTTPException(415, "PDF_REQUIRED")
    try:
        pdf = PdfReader(BytesIO(data), strict=True)
        if pdf.is_encrypted or not len(pdf.pages):
            raise ValueError
    except Exception:
        raise HTTPException(422, "INVALID_PDF") from None

    doc, job = uuid4(), uuid4()
    key = key or str(job)
    kind = backend()
    approved = claims.get("external_approved") is True
    if kind == "s3" and (not approved or claims["classification"] != "GENERAL"):
        raise HTTPException(403, "EXTERNAL_NOT_APPROVED")
    name = object_key(kind, doc, 1, claims["classification"])
    user = claims["sub"]
    attrs = (hashlib.sha256(data).hexdigest(), claims["department"], claims["classification"])
    path = store = version = None
    url = os.environ["DATABASE_URL"]
    status = "QUEUED" if kind == "minio" else "PENDING"
    lock = "SELECT pg_advisory_xact_lock(hashtextextended(%s,0))"
    params = (user + ":" + key,)
    try:
        with psycopg.connect(os.environ["DATABASE_URL"]) as db:
            db.execute(lock, params)
            old = db.execute("""
                SELECT d.id,j.id,d.sha256,d.department,d.classification,j.status,d.backend,d.status,d.version,j.document_version
                FROM jobs j JOIN documents d ON d.id=j.document_id
                WHERE j.requester=%s AND j.idempotency_key=%s
            """, (user, key)).fetchone()
            if old:
                if old[7] == "DELETED" or old[8] != old[9]:
                    raise HTTPException(409, "KEY_RETIRED")
                if old[2:5] != attrs or old[6] != kind:
                    raise HTTPException(409, "KEY_CONFLICT")
                doc, job, status = old[0], old[1], old[5]
            else:
                if kind == "local":
                    path = save(name, data)
                else:
                    store = open_store(kind)
                    version = store.put(name, data, attrs[0])
                db.execute("""
                    INSERT INTO documents(id,owner_id,storage_key,size_bytes,sha256,department,
                                          classification,backend,object_version,external_approved)
                    VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)
                """, (doc, user, name, len(data), *attrs, kind, version, approved))
                db.execute("""INSERT INTO jobs(id,document_id,requester,idempotency_key,status)
                              VALUES (%s,%s,%s,%s,%s)""", (job, doc, user, key, status))
    except HTTPException:
        raise
    except Exception:
        if path or store:
            try:
                # Resolve ambiguous COMMIT before deleting a possibly live object.
                with psycopg.connect(url) as check:
                    check.execute(lock, params)
                    if not check.execute("SELECT 1 FROM documents WHERE id=%s", (doc,)).fetchone():
                        if path:
                            path.unlink(missing_ok=True)
                        else:
                            store.delete(name, version)
            except Exception:
                logging.error("RECONCILE_UPLOAD document_id=%s", doc)
        raise HTTPException(503, "STORAGE_UNAVAILABLE") from None
    if kind == "s3" and status == "PENDING":
        try:
            if dispatch(url, job):
                status = "QUEUED"
        except Exception:
            logging.warning("DISPATCH_PENDING job_id=%s", job)
    return dict(document_id=doc, job_id=job, status=status)
