"""Gateway-issued service tokens. Never forward a user's Cognito token."""

import os
import time
from pathlib import Path

import jwt
from cryptography.hazmat.primitives.asymmetric.rsa import RSAPrivateKey
from cryptography.hazmat.primitives.serialization import load_pem_private_key
from fastapi import HTTPException

from .config import required

ISSUER = "urn:ieum:gateway"
DOCUMENT_AUDIENCE = "document-api"


class Services:
    def __init__(self, key, kid, document_algorithm="RS256", document_key=None):
        if not isinstance(key, RSAPrivateKey) or key.key_size < 2048 or not kid:
            raise ValueError("서비스 서명 키 또는 kid 확인 필요")
        if document_algorithm not in ("RS256", "HS256"):
            raise ValueError("E_JWT_ALGORITHM은 RS256 또는 HS256이어야 합니다.")
        self.key, self.kid = key, kid
        self.document_algorithm = document_algorithm
        self.document_key = document_key
        self.jwks = {
            "keys": [
                dict(
                    jwt.algorithms.RSAAlgorithm.to_jwk(key.public_key(), as_dict=True),
                    kid=kid,
                    alg="RS256",
                    use="sig",
                )
            ]
        }

    @classmethod
    def deployment(cls):
        # Older deployments only set E_JWT_SECRET_FILE. Pin once at startup.
        path = os.getenv("E_JWT_SECRET_FILE", "").strip()
        algorithm = os.getenv("E_JWT_ALGORITHM", "HS256" if path else "RS256").strip()
        return cls(
            load_pem_private_key(Path(required("SERVICE_KEY_FILE")).read_bytes(), None),
            required("SERVICE_KID"),
            algorithm,
            Path(path).read_bytes().strip() if algorithm == "HS256" and path else None,
        )

    def check_document_auth(self):
        if self.document_algorithm == "HS256" and (
            not self.document_key or len(self.document_key) < 32
        ):
            raise HTTPException(503, "E_AUTH_NOT_CONFIGURED")

    def issue(self, user, route, grade, aud, *, pdf_sha256=None):
        now = int(time.time())
        claims = {
            "iss": ISSUER, "sub": user.user_id, "department": user.department,
            "iat": now, "exp": now + 60, "aud": aud,
            "classification": grade.upper(), "route": route.upper(),
        }
        if aud == DOCUMENT_AUDIENCE:
            self.check_document_auth()
            if user.role != "admin" or route not in ("internal", "external"):
                raise HTTPException(403, "DENIED")
            if route == "external" and grade != "general":
                raise HTTPException(403, "ROUTE_DENIED")
            claims["role"] = "admin"
            if pdf_sha256 is not None:
                claims.update(external_approved=route == "external", pdf_sha256=pdf_sha256)
            if self.document_algorithm == "HS256":
                claims["iss"] = "ieum-gateway"
                return jwt.encode(claims, self.document_key, algorithm="HS256")
        elif aud == "D":
            claims.update(role=user.role.upper(), clearance=user.clearance.upper())
        else:
            raise HTTPException(503, "SERVICE_AUTH_NOT_CONFIGURED")
        return jwt.encode(claims, self.key, algorithm="RS256", headers={"kid": self.kid})
