from typing import Optional
import jwt
from jwt import PyJWKClient
from jwt.exceptions import PyJWKClientConnectionError
from fastapi import Header, HTTPException
from rag.config import settings
from rag.schemas import VerifiedUserContext

_jwks_client_cache: dict[str, PyJWKClient] = {}


def _get_signing_key(token: str):
    if settings.INTERNAL_JWT_ALGORITHM == "RS256":
        if settings.INTERNAL_JWT_PUBLIC_KEY:
            return settings.INTERNAL_JWT_PUBLIC_KEY
        if settings.INTERNAL_JWT_JWKS_URL:
            url = settings.INTERNAL_JWT_JWKS_URL
            if url not in _jwks_client_cache:
                _jwks_client_cache[url] = PyJWKClient(
                    url,
                    cache_keys=True,
                    lifespan=300,
                    timeout=settings.INTERNAL_JWT_JWKS_TIMEOUT_SEC,
                )
            return _jwks_client_cache[url].get_signing_key_from_jwt(token).key
        raise ValueError("RS256 public key or JWKS URL not configured")
    return settings.INTERNAL_JWT_SECRET


def verify_internal_token(
    authorization: Optional[str] = Header(default=None),
    x_dev_user: Optional[str] = Header(default="dev-user"),
    x_dev_role: Optional[str] = Header(default="EMPLOYEE"),
    x_dev_dept: Optional[str] = Header(default="HR"),
    x_dev_clearance: Optional[str] = Header(default=None),
    x_dev_classifications: Optional[str] = Header(default="GENERAL"),
    x_dev_classification: Optional[str] = Header(default="GENERAL"),
    x_dev_route: Optional[str] = Header(default=None),
) -> VerifiedUserContext:
    if settings.AUTH_MODE == "dev_bypass":
        role = (x_dev_role or "EMPLOYEE").upper()
        if role not in ("EMPLOYEE", "ADMIN"):
            role = "EMPLOYEE"

        if x_dev_clearance:
            clearance = x_dev_clearance.strip().upper()
        else:
            classes = [c.strip().upper() for c in (x_dev_classifications or "").split(",") if c.strip()]
            clearance = "CONFIDENTIAL" if "CONFIDENTIAL" in classes else "GENERAL"
        if clearance not in ("GENERAL", "CONFIDENTIAL"):
            clearance = "GENERAL"

        classification = (x_dev_classification or "GENERAL").strip().upper()
        if classification not in ("GENERAL", "CONFIDENTIAL", "UNCLASSIFIED"):
            classification = "GENERAL"

        default_route = "INTERNAL" if settings.ROUTE_MODE == "confidential" else "EXTERNAL"
        route = (x_dev_route or default_route).strip().upper()
        if route not in ("INTERNAL", "EXTERNAL"):
            route = default_route

        return VerifiedUserContext(
            user_id=x_dev_user or "dev-user",
            role=role,
            department=(x_dev_dept or "HR").strip().upper(),
            clearance=clearance,
            classification=classification,
            route=route,
        )

    if not authorization or not authorization.startswith("Bearer "):
        raise HTTPException(status_code=401, detail="INVALID_TOKEN")

    token = authorization.split(" ", 1)[1].strip()
    if not token:
        raise HTTPException(status_code=401, detail="INVALID_TOKEN")

    try:
        key = _get_signing_key(token)
        decode_kwargs = {
            "algorithms": [settings.INTERNAL_JWT_ALGORITHM],
            "audience": settings.INTERNAL_JWT_AUDIENCE,
            "options": {
                "require": [
                    "exp",
                    "sub",
                    "role",
                    "department",
                    "clearance",
                    "classification",
                    "route",
                ]
            },
        }
        if settings.INTERNAL_JWT_ISSUER:
            decode_kwargs["issuer"] = settings.INTERNAL_JWT_ISSUER

        payload = jwt.decode(token, key, **decode_kwargs)

        sub = str(payload["sub"]).strip()
        department = str(payload["department"]).strip().upper()
        if not sub or not department:
            raise ValueError("Empty sub or department claim")

        role = str(payload["role"]).strip().upper()
        if role not in ("EMPLOYEE", "ADMIN"):
            raise ValueError(f"Unsupported role: {role}")

        clearance = str(payload["clearance"]).strip().upper()
        if clearance not in ("GENERAL", "CONFIDENTIAL"):
            raise ValueError(f"Unsupported clearance: {clearance}")

        classification = str(payload["classification"]).strip().upper()
        if classification not in ("GENERAL", "CONFIDENTIAL", "UNCLASSIFIED"):
            raise ValueError(f"Unsupported classification: {classification}")

        route = str(payload["route"]).strip().upper()
        if route not in ("INTERNAL", "EXTERNAL"):
            raise ValueError(f"Unsupported route: {route}")

        return VerifiedUserContext(
            user_id=sub,
            role=role,
            department=department,
            clearance=clearance,
            classification=classification,
            route=route,
        )
    except PyJWKClientConnectionError:
        # JWKS 엔드포인트 장애/타임아웃은 인증 실패(401)가 아닌 서비스 장애(503)로 구분
        raise HTTPException(status_code=503, detail="SERVICE_UNAVAILABLE")
    except Exception:
        raise HTTPException(status_code=401, detail="INVALID_TOKEN")
