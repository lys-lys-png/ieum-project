import jwt
from fastapi import Depends, HTTPException, Request, Security
from fastapi.security import HTTPBearer

from app.config import configured


def authorize(request: Request, token=Security(HTTPBearer(auto_error=False))):
    keys = request.app.state.keys
    if not configured(keys):
        raise HTTPException(503, "AUTH_NOT_CONFIGURED")
    if not token:
        raise HTTPException(401, "TOKEN_REQUIRED")
    for issuer, key in keys.items():
        try:
            claims = jwt.decode(
                token.credentials,
                key,
                algorithms=["HS256"],
                issuer=issuer,
                audience="ieum-ops",
                options={
                    "require": ["sub", "exp", "iat", "role", "resources", "scope"]
                },
            )
        except jwt.InvalidTokenError:
            continue
        r = claims["resources"]
        if (
            not claims["sub"]
            or claims["role"] != "admin"
            or claims["scope"] != "ops:read"
            or not isinstance(r, list)
            or not all(isinstance(x, str) for x in r)
        ):
            raise HTTPException(403, "FORBIDDEN")
        return r
    raise HTTPException(401, "INVALID_TOKEN")


def resolve(request: Request, allowed=Depends(authorize)):
    return resolve_target(
        request,
        allowed,
        request.query_params.get("region"),
        request.query_params.get("resource_id"),
    )


def resolve_target(request, allowed, region, resource_id):
    target = request.app.state.targets.get(resource_id)
    if not target or resource_id not in allowed or target.region != region:
        raise HTTPException(403, "RESOURCE_DENIED")
    return target
