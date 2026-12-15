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
    name = f"{doc}.pdf"
    user = claims["sub"]
    attrs = (hashlib.sha256(data).hexdigest(), claims["department"], claims["classification"])
    path = None
    try:
        with psycopg.connect(os.environ["DATABASE_URL"]) as db:
            db.execute("SELECT pg_advisory_xact_lock(hashtextextended(%s,0))", (user + ":" + key,))
            old = db.execute("""
                SELECT d.id,j.id,d.sha256,d.department,d.classification,j.status
                FROM jobs j JOIN documents d ON d.id=j.document_id
                WHERE j.requester=%s AND j.idempotency_key=%s
            """, (user, key)).fetchone()
            if old:
                if old[2:5] != attrs:
                    raise HTTPException(409, "KEY_CONFLICT")
                return dict(document_id=old[0], job_id=old[1], status=old[5])
            db.execute("""
                INSERT INTO documents(id,owner_id,storage_key,size_bytes,sha256,department,classification)
                VALUES (%s,%s,%s,%s,%s,%s,%s)
            """, (doc, user, name, len(data), *attrs))
            db.execute("INSERT INTO jobs(id,document_id,requester,idempotency_key) VALUES (%s,%s,%s,%s)",
                       (job, doc, user, key))
            path = save(name, data)
    except (OSError, psycopg.Error):
        if path:
            path.unlink(missing_ok=True)
        raise HTTPException(503, "STORAGE_UNAVAILABLE") from None
    return dict(document_id=doc, job_id=job, status="PENDING")
