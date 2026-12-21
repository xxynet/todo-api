import hashlib
import json
from time import time
from typing import Annotated

from fastapi import Header, HTTPException
from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from app.access import Actor
from app.models import Todo, TodoRequest
from app.schemas import TodoBatch, TodoCreate

RequestKey = Annotated[str | None, Header(
    alias="Idempotency-Key", pattern=r"^[!-~]{1,128}$",
    description="Unique per user or access key for 24 hours. Reuse only for identical retries.",
)]


def prepare_request(db: Session, actor: Actor, key: RequestKey, payload: TodoCreate | TodoBatch, access) -> TodoRequest | None:
    """Called under the actor's SQLite write lock, in the same transaction as the changes."""
    if key is None:
        return None
    principal = f"key:{actor.key.id}" if actor.key else "session"
    body = json.dumps(payload.model_dump(mode="json", exclude_unset=True), sort_keys=True)
    digest = hashlib.sha256(f"{type(payload).__name__}:{body}".encode()).hexdigest()
    now = int(time())
    db.execute(delete(TodoRequest).where(TodoRequest.expires_at <= now))
    prior = db.get(TodoRequest, (actor.user.id, principal, key))
    if prior:
        if prior.fingerprint != digest:
            raise HTTPException(409, "Idempotency-Key already used for another request")
        # A deleted SQLite row's numeric ID can later point to an unrelated task.
        ids = [item["id"] for item in prior.results]
        query = select(Todo.id, Todo.history_id).where(Todo.id.in_(ids), access, actor.todo_filter())
        current = dict(db.execute(query).all())
        if any(item["id"] not in current or current[item["id"]] != item["history_id"] for item in prior.results):
            raise HTTPException(409, "Original task no longer available")
        return prior
    return TodoRequest(
        user_id=actor.user.id, principal=principal, request_key=key, fingerprint=digest,
        expires_at=now + 86400, results=[],
    )


def commit_todos(db: Session, request: TodoRequest | None, todos: list[Todo]) -> None:
    if request is not None:
        request.results = [{"id": task.id, "history_id": task.history_id} for task in todos]
        db.add(request)
    db.commit()
