"""Keep the original E target and registration scope across restarts."""
import sqlite3
from contextlib import closing, contextmanager
from hashlib import sha256
from typing import Annotated
from uuid import UUID

from fastapi import Depends, Form, Header, HTTPException, UploadFile

from .dlp import PDF_LIMIT, inspect_pdf
from .policy import allowed, manage, pdf_route
from .schemas import User, Registration, Document


@contextmanager
def database(path):
    if not path:
        raise HTTPException(503, "DOCUMENT_STATE_UNAVAILABLE")
    try:
        with closing(sqlite3.connect(path)) as db, db:
            db.execute("""CREATE TABLE IF NOT EXISTS registrations (
                job TEXT PRIMARY KEY, doc TEXT NOT NULL, owner TEXT NOT NULL,
                dept TEXT NOT NULL, grade TEXT NOT NULL, route TEXT NOT NULL,
                endpoint TEXT NOT NULL)""")
            db.execute("CREATE INDEX IF NOT EXISTS docs ON registrations(doc)")
            yield db
    except sqlite3.Error:
        raise HTTPException(503, "DOCUMENT_STATE_UNAVAILABLE") from None


def register_document_routes(app, current, api, settings):
    def endpoint_id(route):
        return sha256(api.address("E", route).encode()).hexdigest()

    @app.post("/documents", status_code=202)
    def upload(
        file: UploadFile,
        u: Annotated[User, Depends(current)],
        department: Annotated[str | None, Form()] = None,
        classification: Annotated[str, Form()] = "unclassified",
        idempotency_key: Annotated[str | None, Header(
            pattern=r"^[a-zA-Z0-9._-]{1,128}$"
        )] = None,
    ) -> Registration:
        dept = u.department if department is None else department
        grade = classification.lower()
        manage(u, dept, grade, "document:upload")
        if file.content_type != "application/pdf":
            raise HTTPException(415, "PDF_REQUIRED")
        raw = file.file.read(PDF_LIMIT + 1)
        route, grade = pdf_route(u, dept, grade, raw, inspect_pdf(raw), settings)
        target = endpoint_id(route)
        with database(settings.document_db) as db:
            reg = api.register(u, route, grade, raw, idempotency_key)
            record = (str(reg.job_id), str(reg.document_id), u.user_id,
                      dept, grade, route, target)
            db.execute("INSERT OR IGNORE INTO registrations VALUES (?,?,?,?,?,?,?)", record)
            saved = db.execute("SELECT * FROM registrations WHERE job=?", record[:1]).fetchone()
            if saved != record:
                raise HTTPException(502, "E_ID_MISMATCH")
        return reg

    def lookup(u, kind, uid):
        if not allowed(u, "document:status"):
            raise HTTPException(403, "DENIED")
        column = "job" if kind == "jobs" else "doc"
        with database(settings.document_db) as db:
            row = db.execute(
                f"SELECT doc, grade, route, endpoint FROM registrations WHERE {column}=? "
                "AND owner=? AND dept=? ORDER BY rowid DESC LIMIT 1",
                (str(uid), u.user_id, u.department),
            ).fetchone()
        if not row:
            raise HTTPException(404, "NOT_FOUND")
        doc, grade, route, target = row
        manage(u, u.department, grade, "document:status")
        if endpoint_id(route) != target:
            raise HTTPException(503, "JOB_TARGET_CHANGED")
        result = api.lookup(u, route, grade, kind, uid)
        if str(result.document_id) != doc or (kind == "jobs" and result.job_id != uid):
            raise HTTPException(502, "E_ID_MISMATCH")
        return result

    @app.get("/jobs/{job_id}")
    def status(job_id: UUID, u: Annotated[User, Depends(current)]) -> Registration:
        return lookup(u, "jobs", job_id)

    @app.get("/documents/{document_id}")
    def document(document_id: UUID, u: Annotated[User, Depends(current)]) -> Document:
        return lookup(u, "documents", document_id)
