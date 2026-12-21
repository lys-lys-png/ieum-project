"""IEUM Security Gateway. 시작 명령은 uvicorn gateway.main:production --factory."""

from typing import Annotated
from uuid import uuid4

from fastapi import Depends, FastAPI, HTTPException, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer

from .auth import Auth
from .config import Settings
from .document_routes import register_document_routes
from .policy import allowed, classify
from .router import Downstream
from .schemas import Question, User
from .service_auth import Services


def production():
    settings = Settings.deployment()
    auth = Auth.cognito()
    services = Services.deployment()
    app = FastAPI(title="IEUM Security Gateway")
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
        response = await call_next(request)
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

    @app.get("/.well-known/jwks.json")
    def keys():
        return services.jwks

    @app.get("/me")
    def me(u: Annotated[User, Depends(current)]):
        return u

    @app.get("/auth/me")
    def profile(u: Annotated[User, Depends(current)]):
        return {"sub": u.user_id, "role": u.role, "department": u.department,
                "clearance": u.clearance.upper()}

    @app.post("/chat")
    def chat(request: Request, q: Question, u: Annotated[User, Depends(current)]):
        if not allowed(u, "chat:use"):
            raise HTTPException(403, "DENIED")
        if not q.question.strip():
            raise HTTPException(422, "EMPTY_QUESTION")
        route, grade = classify(q, settings)
        return api.chat(u, route, grade, q, request.state.rid)

    register_document_routes(app, current, api, settings)
    return app
