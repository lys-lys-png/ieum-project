"""사용자 access token 전용. 사용자명과 직급은 권한 판정에 쓰지 않는다."""

from hashlib import sha256

import jwt
from fastapi import HTTPException

from .config import digests, required
from .schemas import User


def one(groups, valid):
    found = [g for g in groups if g in valid]
    if len(found) != 1:
        raise HTTPException(403, "INVALID_GROUPS")
    return found[0]


class Auth:
    def __init__(self, issuer, client_id, keys, profiles=None):
        self.issuer, self.client_id, self.keys = issuer, client_id, keys
        self.profiles = profiles or {}

    @classmethod
    def cognito(cls):
        issuer = required("COGNITO_ISSUER").rstrip("/")
        url = required("COGNITO_JWKS_URL")
        if (
            not issuer.startswith("https://")
            or url != issuer + "/.well-known/jwks.json"
        ):
            raise ValueError("Cognito issuer와 JWKS 주소를 확인하세요.")
        jwks = jwt.PyJWKClient(url, timeout=5)
        return cls(issuer, required("COGNITO_CLIENT_ID"), jwks.get_signing_key)

    def verify(self, token):
        try:
            h = jwt.get_unverified_header(token)
            if h["alg"] != "RS256" or not isinstance(h["kid"], str) or not h["kid"]:
                raise ValueError
            key = self.keys(h["kid"]).key
            c = jwt.decode(
                token,
                key,
                algorithms=["RS256"],
                issuer=self.issuer,
                options={"require": ["exp", "iss", "sub", "client_id", "token_use"]},
            )
            if (
                c["token_use"] != "access"
                or c["client_id"] != self.client_id
                or not c["sub"]
            ):
                raise ValueError
        except (jwt.exceptions.PyJWKClientConnectionError, OSError):
            raise HTTPException(503, "USER_JWKS_UNAVAILABLE") from None
        except (jwt.PyJWTError, ValueError, TypeError, KeyError, OverflowError):
            raise HTTPException(401, "INVALID_TOKEN") from None
        groups = c.get("cognito:groups")
        if not isinstance(groups, list) or not all(isinstance(g, str) for g in groups):
            raise HTTPException(403, "INVALID_GROUPS")
        depts = {"dept_hr": "HR", "dept_finance": "Finance", "dept_it": "IT"}
        name, position = self.profiles.get(c["sub"], ("사용자", ""))
        role = one(groups, ["employee", "admin"])
        # Re-read the mounted allowlist on each request so a revocation
        # does not require a new token or a Gateway restart.
        ops = False
        if role == "admin":
            try:
                ops = sha256(c["sub"].encode()).hexdigest() in digests("INFRA_READ_SUBS_FILE")
            except (OSError, ValueError):
                pass  # Missing or malformed permissions always deny operations.
        return User(
            user_id=c["sub"],
            name=name,
            position=position,
            role=role,
            can_read_ops=ops,
            department=depts[one(groups, depts)],
            clearance=one(groups, ["clearance_general", "clearance_confidential"])[10:],
        )
