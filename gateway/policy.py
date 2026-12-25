from hashlib import sha256

from fastapi import HTTPException

from .dlp import reject_credentials, sensitive


def allowed(user, permission):
    if permission in ("chat:use", "document:read_general"):
        return True
    if permission == "document:read_confidential":
        return user.clearance == "confidential"
    if permission in (
        "document:upload",
        "document:list",
        "document:status",
        "document:delete",
    ):
        return user.role == "admin"
    if permission == "infra:read":
        return user.role == "admin" and user.can_read_ops
    return False


def manage(u, dept, grade, permission):
    if (
        not allowed(u, permission)
        or u.department != dept
        or grade not in ("general", "confidential", "unclassified")
        or (grade != "unclassified" and not allowed(u, "document:read_" + grade))
    ):
        raise HTTPException(403, "DENIED")


def classify(q, settings):

    # 인증정보가 포함된 요청은 권한과 관계없이 차단
    for text in (q.question, *q.history, q.attachment):
        reject_credentials(text)

    # 기존 민감정보 검사
    if any(sensitive(t) for t in [
        q.question, *q.history, q.attachment
    ]):
        return "internal", "confidential"

    # 기존 외부 반출 승인 검사
    parts = [q.question, *q.history]

    if q.attachment:
        parts.append(q.attachment)

    if all(
        sha256(part.encode()).hexdigest() in settings.questions
        for part in parts
    ):
        return "external", "general"

    return "internal", "unclassified"


def pdf_route(u, department, grade, data, restricted, settings):
    if restricted:
        grade = "confidential"
    manage(u, department, grade, "document:upload")
    external = grade == "general" and sha256(data).hexdigest() in settings.pdfs
    return ("external" if external else "internal"), grade
