"""IEUM Security Gateway. 시작 명령은 uvicorn gateway.main:production --factory."""

import os
from pathlib import Path
from typing import Annotated
from uuid import uuid4

from fastapi import Depends, FastAPI, HTTPException, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer

from . import audit, secure_chat
from .auth import Auth
from .chat_store import Store
from .config import Settings
from .document_routes import database, register_document_routes
from .policy import allowed, classify
from .router import Downstream
from .schemas import Question, User
from .service_auth import Services


def production():
    settings = Settings.deployment()
    auth = Auth.cognito()
    services = Services.deployment()
    enabled = os.getenv("CHAT_ENABLED", "false").lower()
    if enabled not in ("true", "false"):
        raise ValueError("CHAT_ENABLED")
    if enabled == "false" and os.getenv("CHAT_REFERENCES_ENABLED", "false").lower() != "false":
        raise ValueError("CHAT_REFERENCES_ENABLED requires CHAT_ENABLED=true")
    store = Store() if enabled == "true" else None
    app = FastAPI(title="IEUM Security Gateway", lifespan=store.lifespan if store else None)
    api = Downstream(settings, services)

    bearer = HTTPBearer(auto_error=False)

    def current(creds: Annotated[HTTPAuthorizationCredentials | None, Depends(bearer)]):
        if not creds:
            raise HTTPException(401, "INVALID_TOKEN")
        return auth.verify(creds.credentials)

    @app.middleware("http")
    async def trace(request: Request, call_next):
        s = request.state
        s.rid = uuid4().hex
        token = audit.start(s.rid) if request.url.path in ("/chat", "/chat/session") else None
        status = 500
        try:
            response = await call_next(request)
            status = response.status_code
        finally:
            if token is not None:
                audit.finish(token, status)
        response.headers["X-Request-ID"] = s.rid
        response.headers["Cache-Control"] = "no-store"
        return response

    @app.exception_handler(HTTPException)
    @app.exception_handler(RequestValidationError)
    async def error(request, exc):
        status, code = (
            (422, "INVALID_INPUT")
            if isinstance(exc, RequestValidationError)
            else (exc.status_code, exc.detail)
        )
        return JSONResponse(
            {"error": {"code": code}, "request_id": request.state.rid},
            status_code=status,
        )

    @app.get("/health")
    def health():
        return {"status": "ok", "service": "security-gateway", "mode": settings.mode}

    @app.get("/ready")
    def ready():
        # Local prerequisites only. Do not send documents or call AWS from a probe.
        api.address("D", "internal")
        if store:
            if store.references:
                api.address("D", "external")
            store.ready()
        api.address("E", "internal")
        services.check_document_auth()
        if not Path(settings.document_db).is_absolute():
            raise HTTPException(503, "DOCUMENT_STATE_UNAVAILABLE")
        with database(settings.document_db) as db:
            db.execute("BEGIN IMMEDIATE")
            db.execute("UPDATE registrations SET endpoint=endpoint WHERE 0")
        return {"status": "ok"}

    @app.get("/.well-known/jwks.json")
    def keys():
        return services.jwks

    @app.get("/me")
    def me(u: Annotated[User, Depends(current)]):
        return {**u.model_dump(), "chat_enabled": store is not None}

    @app.get("/auth/me")
    def profile(u: Annotated[User, Depends(current)]):
        return {
            "sub": u.user_id,
            "role": u.role,
            "department": u.department,
            "clearance": u.clearance.upper(),
        }

    if store:
        secure_chat.register(app, current, api, store)
    else:

        @app.post("/chat")
        def chat(request: Request, q: Question, u: Annotated[User, Depends(current)]):
            if q.session_id is not None or q.evidence_ids:
                raise HTTPException(409, "CHAT_DISABLED")
            if not allowed(u, "chat:use"):
                raise HTTPException(403, "DENIED")
            if not q.question.strip():
                raise HTTPException(422, "EMPTY_QUESTION")
            route, grade = classify(q, settings)
            return api.chat(u, route, grade, q, request.state.rid)

    register_document_routes(app, current, api, settings, store)
    return app
