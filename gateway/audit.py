"""Per-request metadata only. No user, session, prompt or token in the log."""

import json
import logging
from contextvars import ContextVar
from datetime import datetime, timezone

_current = ContextVar("chat_audit", default=None)
logger = logging.getLogger("uvicorn.error")


def start(rid):
    return _current.set(
        dict(request_id=rid, external_attempts=0, external_retries=0, internal_attempts=0, route="none")
    )


def record(**fields):
    if (event := _current.get()) is not None:
        event.update(fields)


def sent(route):
    event = _current.get()
    if event is not None:
        event["route"] = route
        event[route + "_attempts"] += 1


def finish(token, status):
    event = _current.get()
    _current.reset(token)
    logger.info(
        json.dumps(
            dict(
                event,
                event="gateway_chat",
                http_status=status,
                at=datetime.now(timezone.utc).isoformat(),
            )
        )
    )
