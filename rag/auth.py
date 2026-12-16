from typing import Optional
import jwt
from fastapi import Header, HTTPException
from rag.config import settings
from rag.schemas import VerifiedUserContext


def verify_internal_token(
    authorization: Optional[str] = Header(default=None),
    x_dev_user: Optional[str] = Header(default="dev-user"),
    x_dev_role: Optional[str] = Header(default="EMPLOYEE"),
    x_dev_dept: Optional[str] = Header(default="HR"),
    x_dev_classifications: Optional[str] = Header(default="GENERAL"),
) -> VerifiedUserContext:
    if settings.AUTH_MODE == "dev_bypass":
        classes = [c.strip().upper() for c in (x_dev_classifications or "").split(",") if c.strip()]
        valid_classes = [c for c in classes if c in ("GENERAL", "CONFIDENTIAL")] or ["GENERAL"]
        role = (x_dev_role or "EMPLOYEE").upper()
        if role not in ("EMPLOYEE", "ADMIN"):
            role = "EMPLOYEE"
        return VerifiedUserContext(
            user_id=x_dev_user or "dev-user",
            role=role,
            department=(x_dev_dept or "HR").upper(),
            allowed_classifications=valid_classes,
        )

    if not authorization or not authorization.startswith("Bearer "):
        raise HTTPException(status_code=401, detail="Missing internal service token")

    token = authorization.split(" ", 1)[1]
    try:
        decode_kwargs = {
            "algorithms": ["HS256"],
            "audience": settings.INTERNAL_JWT_AUDIENCE,
            "options": {"require": ["exp", "sub", "role", "department"]},
        }
        if settings.INTERNAL_JWT_ISSUER:
            decode_kwargs["issuer"] = settings.INTERNAL_JWT_ISSUER

        payload = jwt.decode(token, settings.INTERNAL_JWT_SECRET, **decode_kwargs)
        role = str(payload["role"]).upper()
        if role not in ("EMPLOYEE", "ADMIN"):
            raise ValueError(f"Unsupported role claim: {role}")

        # E의 단일 classification 클레임과 리스트형 allowed_classifications 모두 호환
        # UNCLASSIFIED 문서는 외부 유출 방지를 위해 기본 검색 허용 목록에서 제외
        if "allowed_classifications" in payload:
            raw_classes = payload["allowed_classifications"]
        elif "classification" in payload:
            raw_classes = [payload["classification"]]
        else:
            raw_classes = ["GENERAL"]

        if isinstance(raw_classes, str):
            raw_classes = [c.strip() for c in raw_classes.split(",") if c.strip()]

        valid_classes = [str(c).upper() for c in raw_classes if str(c).upper() in ("GENERAL", "CONFIDENTIAL")]
        if not valid_classes:
            valid_classes = ["GENERAL"]

        return VerifiedUserContext(
            user_id=str(payload["sub"]),
            role=role,
            department=str(payload["department"]).upper(),
            allowed_classifications=valid_classes,
        )
    except Exception as e:
        raise HTTPException(status_code=401, detail=f"Invalid internal token: {e}")
