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
        payload = jwt.decode(
            token,
            settings.INTERNAL_JWT_SECRET,
            algorithms=["HS256"],
            audience=settings.INTERNAL_JWT_AUDIENCE,
            options={"require": ["exp", "sub", "role", "department"]},
        )
        role = str(payload["role"]).upper()
        if role not in ("EMPLOYEE", "ADMIN"):
            raise ValueError(f"Unsupported role claim: {role}")
        raw_classes = payload.get("allowed_classifications", ["GENERAL"])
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
