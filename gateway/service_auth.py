"""서비스 키와 사용자 키를 분리한다. 문서 작업 별칭은 C에서만 해석한다."""

import base64
import json
import time
from pathlib import Path

import jwt
from cryptography.fernet import Fernet, InvalidToken
from cryptography.hazmat.primitives.asymmetric.rsa import RSAPrivateKey
from cryptography.hazmat.primitives.serialization import load_pem_private_key
from fastapi import HTTPException

from .config import required

ISSUER = "urn:ieum:gateway"


class Services:
    def __init__(self, key, kid, handle_key=None):
        if not isinstance(key, RSAPrivateKey) or key.key_size < 2048 or not kid:
            raise ValueError("서비스 서명 키 또는 kid 확인 필요")
        self.key, self.kid = key, kid
        self.jobs = Fernet(handle_key) if handle_key else None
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

        path = os.getenv("JOB_HANDLE_KEY_FILE")
        return cls(
            load_pem_private_key(Path(required("SERVICE_KEY_FILE")).read_bytes(), None),
            required("SERVICE_KID"),
            Path(path).read_bytes().strip() if path else None,
        )

    def issue(self, user, route, grade, aud):
        if not aud:
            raise HTTPException(503, "SERVICE_AUTH_NOT_CONFIGURED")
        return jwt.encode(
            {
                "iss": ISSUER,
                "aud": aud,
                "exp": int(time.time()) + 60,
                "sub": user.user_id,
                "role": user.role,
                "department": user.department,
                "clearance": user.clearance,
                "classification": grade,
                "route": route,
            },
            self.key,
            algorithm="RS256",
            headers={"kid": self.kid},
        )

    # C 내부용 불투명 별칭. E 계약은 그대로 유지하며 타 경로로 재조회하지 않는다.
    def seal(self, data):
        return self.jobs.encrypt(json.dumps(data).encode()).decode()

    def open(self, handle):
        if self.jobs is None:
            raise HTTPException(503, "JOB_KEY_UNAVAILABLE")
        try:
            if (
                len(handle) > 4096
                or base64.urlsafe_b64encode(base64.urlsafe_b64decode(handle)).decode()
                != handle
            ):
                raise ValueError
            return json.loads(self.jobs.decrypt(handle.encode()))
        except (InvalidToken, ValueError, TypeError):
            raise HTTPException(404, "JOB_UNKNOWN") from None
