"""Separate credentials for D and E."""

import time
from pathlib import Path

import jwt
from cryptography.hazmat.primitives.asymmetric.rsa import RSAPrivateKey
from cryptography.hazmat.primitives.serialization import load_pem_private_key
from fastapi import HTTPException

from .config import required

ISSUER = "urn:ieum:gateway"


class Services:
    def __init__(self, key, kid, document_key=None):
        if not isinstance(key, RSAPrivateKey) or key.key_size < 2048 or not kid:
            raise ValueError("서비스 서명 키 또는 kid 확인 필요")
        self.key, self.kid = key, kid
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
        import os

        path = os.getenv("E_JWT_SECRET_FILE")
        return cls(
            load_pem_private_key(Path(required("SERVICE_KEY_FILE")).read_bytes(), None),
            required("SERVICE_KID"),
            Path(path).read_bytes().strip() if path else None,
        )

    def issue(self, user, route, grade, aud):
        now = int(time.time())
        claims = {
            "sub": user.user_id, "department": user.department,
            "iat": now, "exp": now + 60, "aud": aud,
            "classification": grade.upper(),
        }
        if aud == "document-api":
            if not self.document_key or len(self.document_key) < 32:
                raise HTTPException(503, "E_AUTH_NOT_CONFIGURED")
            if user.role != "admin":
                raise HTTPException(403, "DENIED")
            claims.update(iss="ieum-gateway", role="admin")
            return jwt.encode(claims, self.document_key, algorithm="HS256")
        if aud != "D":
            raise HTTPException(503, "SERVICE_AUTH_NOT_CONFIGURED")
        claims.update(iss=ISSUER, role=user.role.upper(),
                      clearance=user.clearance.upper(), route=route.upper())
        return jwt.encode(claims, self.key, algorithm="RS256", headers={"kid": self.kid})
