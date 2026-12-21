"""관리자 PDF 등록과 작업 상태 조회. 하위 API 호출 전에 권한을 다시 확인한다."""

from hashlib import sha256
from typing import Annotated

from fastapi import Depends, Form, HTTPException, UploadFile

from .dlp import inspect_pdf
from .policy import allowed, manage, pdf_route
from .schemas import Grade, User


def register_document_routes(app, current, api, services, settings):
    def endpoint_id(route):
        return sha256(api.address("E", route).encode()).hexdigest()

    @app.post("/documents", status_code=202)
    def upload(
        file: UploadFile,
        department: Annotated[str, Form()],
        classification: Annotated[Grade, Form()],
        u: Annotated[User, Depends(current)],
    ):
        manage(u, department, classification, "document:upload")
        raw = file.file.read(2_000_001)
        route, grade = pdf_route(
            u, department, classification, raw, inspect_pdf(raw), settings
        )
        if services.jobs is None:
            raise HTTPException(503, "JOB_KEY_UNAVAILABLE")
        reg = api.register(u, route, grade, raw)
        alias = services.seal(
            {
                "dept": u.department,
                "grade": grade,
                "route": route,
                "job": reg.job_id,
                "doc": reg.document_id,
                "version": reg.version,
                "endpoint": endpoint_id(route),
            }
        )
        return reg.model_dump(exclude_none=True) | {"job_id": alias}

    @app.get("/jobs/{id}")
    def status(id: str, u: Annotated[User, Depends(current)]):
        if not allowed(u, "document:status"):
            raise HTTPException(403, "DENIED")
        info = services.open(id)
        manage(u, info["dept"], info["grade"], "document:status")
        route = info["route"]
        if endpoint_id(route) != info["endpoint"]:
            raise HTTPException(503, "JOB_TARGET_CHANGED")
        result = api.status(u, route, info["grade"], info["job"])
        return result.model_dump(exclude_none=True) | {
            "document_id": info["doc"],
            "mode": settings.mode,
        }
