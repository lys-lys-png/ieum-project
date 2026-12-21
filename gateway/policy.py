from hashlib import sha256

from fastapi import HTTPException

from .dlp import sensitive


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
    # 별도 부여 근거가 없는 infra:read, security:read 등은 기본 거부한다.
    return False


def manage(u, dept, grade, permission):
    if (
        not allowed(u, permission)
        or u.department != dept
        or grade not in ("general", "confidential")
        or not allowed(u, "document:read_" + grade)
    ):
        raise HTTPException(403, "DENIED")


def classify(q, settings):
    if any(sensitive(t) for t in [q.question, *q.history, q.attachment]):
        return "internal", "confidential"
    if (
        not q.history
        and not q.attachment
        and sha256(q.question.encode()).hexdigest() in settings.questions
    ):
        return "external", "general"
    return "internal", "unclassified"


def pdf_route(u, department, grade, data, text, settings):
    if sensitive(text):
        grade = "confidential"
    manage(u, department, grade, "document:upload")
    external = grade == "general" and sha256(data).hexdigest() in settings.pdfs
    return ("external" if external else "internal"), grade
