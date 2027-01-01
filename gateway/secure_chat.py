"""Option 5. The client can choose server-issued handles, never submit evidence."""

import json
from typing import Annotated, Literal
from uuid import UUID

from fastapi import Depends, HTTPException, Request
from pydantic import BaseModel, ConfigDict, Field

from . import audit
from . import chat_store as store
from .dlp import sensitive
from .policy import allowed, classify
from .schemas import Question, Source, User

MAX_SELECTED = 8


class Command(BaseModel):
    model_config = ConfigDict(extra="forbid")
    action: Literal["create", "status", "prepare", "confirm", "cancel", "close", "select", "remove"]
    session_id: UUID | None = None
    revision: int | None = Field(None, ge=0, strict=True)
    evidence_id: UUID | None = None


class SessionQuestion(Question):
    model_config = ConfigDict(extra="forbid")
    session_id: UUID
    revision: int = Field(ge=0, strict=True)
    evidence_ids: list[UUID] = Field(default_factory=list, max_length=MAX_SELECTED)


class Resolved(Source):
    status: Literal["READY"]
    classification: Literal["GENERAL"]
    excerpt: str = Field(min_length=1, max_length=32000)


def view(db, row, user):
    items = []
    for item in store.candidates(db, row["id"], user):
        if row["state"] != "GENERAL" and not item["selected"]:
            continue
        # Excerpts never leave the internal backend.
        public = {k: v for k, v in item["payload"].items() if k != "excerpt"}
        items.append({**item, "payload": public})
    return dict(session_id=row["id"], state=row["state"], revision=row["revision"], evidence=items)


def selected(db, row, user, ids, limit):
    if len(set(ids)) != len(ids):
        raise HTTPException(422, "DUPLICATE_EVIDENCE")
    active = {e["id"]: e for e in store.candidates(db, row["id"], user) if e["selected"]}
    refs = []
    for eid in ids:
        if eid not in active:
            raise HTTPException(409, "EVIDENCE_UNAVAILABLE")
        e = active[eid]
        refs.append(dict(evidence_id=str(eid), kind=e["kind"], **e["payload"]))
    if len(refs) > MAX_SELECTED or len(json.dumps(refs, ensure_ascii=False).encode()) > limit:
        raise HTTPException(413, "EVIDENCE_TOO_LARGE")
    return refs


def choose(db, row, user, cmd, api, config, rid):
    sid = row["id"]
    items = store.candidates(db, sid, user)
    item = next((e for e in items if e["id"] == cmd.evidence_id), None)
    if not item:
        raise HTTPException(409, "EVIDENCE_UNAVAILABLE")
    if cmd.action == "remove":
        db.execute("DELETE FROM ieum_chat.evidence WHERE session_id=%s AND id=%s", (sid, item["id"]))
        return
    if not config.references:
        raise HTTPException(409, "EVIDENCE_UNAVAILABLE")
    if row["state"] != "GENERAL" or item["selected"]:
        raise HTTPException(409, "CHAT_STATE_CONFLICT")
    if sum(e["selected"] for e in items) >= MAX_SELECTED:
        raise HTTPException(413, "EVIDENCE_TOO_LARGE")
    data = item["payload"]
    if item["kind"] == "document":
        if not config.resolve_path:
            raise HTTPException(503, "RESOLVE_NOT_CONFIGURED")
        resolved = api.send(
            user,
            "external",
            "general",
            "D",
            "POST",
            config.resolve_path,
            Resolved,
            headers={"X-Request-ID": rid},
            json=data,
        )
        if (
            any(getattr(resolved, k) != v for k, v in data.items())
            or not resolved.excerpt.strip()
            or sensitive(resolved.excerpt)
        ):
            raise HTTPException(502, "D_UNSAFE_EVIDENCE")
        data["excerpt"] = resolved.excerpt
    store.select(db, sid, item["id"], data)
    ids = [e["id"] for e in items if e["selected"]] + [item["id"]]
    selected(db, row, user, ids, config.limit)


def change(db, user, cmd, api, config, rid):
    sid = cmd.session_id
    if cmd.action == "create":
        if sid is not None:
            raise HTTPException(422, "INVALID_SESSION")
        return view(db, store.create(db, user), user)
    if sid is None:
        raise HTTPException(422, "INVALID_SESSION")
    if cmd.action == "close":
        # Idempotent even after timeout or a privilege change. Cascade removes evidence.
        db.execute("DELETE FROM ieum_chat.sessions WHERE id=%s AND owner_id=%s", (sid, user.user_id))
        return {"state": "CLOSED"}
    if cmd.action != "status" and cmd.revision is None:
        raise HTTPException(422, "REVISION_REQUIRED")
    row = store.lock(db, user, sid, cmd.revision)
    state = row["state"]
    if cmd.action == "status":
        return view(db, row, user)
    if cmd.action in ("select", "remove"):
        choose(db, row, user, cmd, api, config, rid)
    else:
        if not allowed(user, "document:read_confidential"):
            raise HTTPException(403, "CLASSIFICATION_DENIED")
        state = {
            ("GENERAL", "prepare"): "PENDING",
            ("PENDING", "cancel"): "GENERAL",
            ("PENDING", "confirm"): "SECURE",
        }.get((state, cmd.action))
        if not state:
            raise HTTPException(409, "CHAT_STATE_CONFLICT")
        if state == "SECURE":
            db.execute("DELETE FROM ieum_chat.evidence WHERE session_id=%s AND NOT selected", (sid,))
    return view(db, store.advance(db, row, state), user)


def register(app, current, api, config):
    @app.post("/chat/session")
    def command(cmd: Command, request: Request, u: Annotated[User, Depends(current)]):
        with config.transaction() as db:
            result = change(db, u, cmd, api, config, request.state.rid)
        audit.record(action=cmd.action, state=result["state"])
        return result

    @app.post("/chat")
    def chat(request: Request, q: SessionQuestion, u: Annotated[User, Depends(current)]):
        if not allowed(u, "chat:use") or not q.question.strip():
            raise HTTPException(403, "DENIED")
        rid = request.state.rid
        with config.transaction() as db:
            row = store.lock(db, u, q.session_id, q.revision)
            state = row["state"]
            audit.record(state=state, action="chat")
            if state == "PENDING":
                raise HTTPException(409, "CONSENT_REQUIRED")
            route, grade = classify(q, api.cfg)
            if state == "GENERAL" and grade == "confidential":
                if not allowed(u, "document:read_confidential"):
                    raise HTTPException(403, "CLASSIFICATION_DENIED")
                audit.record(state="PENDING")
                return {"session": view(db, store.advance(db, row, "PENDING"), u)}
            if state == "SECURE":
                if q.include_ops or not allowed(u, "document:read_confidential"):
                    raise HTTPException(403, "OPS_NOT_ALLOWED")
                # Explicit secure consent is a one-way elevation of classification.
                route, grade = "internal", "confidential"
            elif q.evidence_ids:
                raise HTTPException(403, "CONSENT_REQUIRED")
            if q.evidence_ids and not config.references:
                raise HTTPException(409, "EVIDENCE_UNAVAILABLE")
            refs = selected(db, row, u, q.evidence_ids, config.limit)
            answer = api.chat(u, route, grade, q, rid, refs)
            if refs:
                # Discard even a successful late response if evidence expired or was revoked.
                selected(db, row, u, q.evidence_ids, config.limit)
            if config.references and route == "external" and u.clearance == "confidential":
                db.execute(
                    "DELETE FROM ieum_chat.evidence WHERE session_id=%s AND NOT selected", (row["id"],)
                )
                if config.resolve_path:
                    for source in answer.sources:
                        store.offer(db, row["id"], "document", source.model_dump())
                for op in answer.ops_evidence:
                    if op["status"] == "ok" and not op["data"].get("mock"):
                        store.offer(db, row["id"], "ops", op)
            session = view(db, store.advance(db, row, state), u)
            return {**answer.model_dump(), "session": session}
