from time import time
from uuid import uuid4

from fastapi import APIRouter, Query
from fastapi.encoders import jsonable_encoder
from sqlalchemy import or_, select
from sqlalchemy.orm import Session

from app.access import Actor
from app.api.auth import CurrentUser, DbSession
from app.models import Todo, TodoEvent
from app.schemas import TodoEventRead

router = APIRouter(tags=["history"])


def state(todo: Todo) -> dict:
    return jsonable_encoder({
        "title": todo.title, "description": todo.description, "completed": todo.completed,
        "category_id": todo.category_id, "tags": todo.tag_names, "sort_order": todo.sort_order,
        "scheduled_start_at": todo.scheduled_start_at, "scheduled_end_at": todo.scheduled_end_at,
        "parent_id": todo.parent_id, "image_ids": todo.image_ids,
    })


def record(db: Session, actor: Actor, todo: Todo, action: str, changes: dict | None = None):
    snapshot = actor.snapshot()
    if action == "create":
        todo.created_by = snapshot
    todo.updated_by = snapshot
    if not todo.history_id:
        # SQLite can reuse deleted todo IDs. Keep a separate, stable per-task timeline.
        todo.history_id = uuid4().hex
    db.add(TodoEvent(
        history_id=todo.history_id, todo_id=todo.id, title=todo.title,
        actor=snapshot, actor_id=actor.user.id, owner_id=todo.user_id,
        occurred_at=int(time()), action=action, changes=changes or {},
    ))


def record_changes(db: Session, actor: Actor, todo: Todo, before: dict):
    changes = {k: [before[k], v] for k, v in state(todo).items() if v != before[k]}
    if changes:
        actor.check_related(todo)
        action = "update"
        if "completed" in changes:
            action = "complete" if todo.completed else "reopen"
        elif "category_id" in changes:
            action = "move"
        elif "sort_order" in changes:
            action = "reorder"
        record(db, actor, todo, action, changes)


@router.get("/todo-history", response_model=list[TodoEventRead])
def history(
    user: CurrentUser, db: DbSession, history_id: str | None = None,
    before: int | None = None, limit: int = Query(30, ge=1, le=100),
):
    query = select(TodoEvent).where(or_(TodoEvent.owner_id == user.id, TodoEvent.actor_id == user.id))
    if history_id:
        query = query.where(TodoEvent.history_id == history_id)
    if before is not None:
        query = query.where(TodoEvent.id < before)
    return db.scalars(query.order_by(TodoEvent.id.desc()).limit(limit)).all()
