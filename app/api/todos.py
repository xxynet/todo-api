from datetime import datetime, timezone
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Query, Response, status
from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session, joinedload, selectinload, with_expression, with_loader_criteria

from app.access import Actor, CurrentActor
from app.api.history import record, record_changes, state
from app.api.categories import get_category_or_404, require_category_editor
from app.api.todo_query import TodoQuery
from app.api.todo_requests import RequestKey, commit_todos, prepare_request
from app.api.users import is_admin
from app.database import get_db
from app.models import Category, CategoryPermission, Tag, Todo, User
from app.schemas import BatchCreate, TodoBatch, TodoCreate, TodoRead, TodoUpdate, validate_schedule
from app.todo_images import image_response, remove_image, store_image

router = APIRouter(prefix="/todos", tags=["todos"])
DbSession = Annotated[Session, Depends(get_db)]


def todo_access_filter(current_user: User, *, edit: bool = False):
    if is_admin(current_user):
        return or_(Todo.user_id == current_user.id, Todo.category_id.is_not(None))
    categories = select(CategoryPermission.category_id).where(CategoryPermission.user_id == current_user.id)
    if edit:
        categories = categories.where(CategoryPermission.role == "edit")
    return or_(Todo.user_id == current_user.id, Todo.category_id.in_(categories))


def visible_todos(actor: Actor):
    current_user = actor.user
    editable = todo_access_filter(current_user, edit=True) & actor.todo_filter(edit=True)
    if not actor.allows("todos:update"):
        editable = False
    statement = (
        select(Todo)
        .where(todo_access_filter(current_user), actor.todo_filter())
        .options(
            with_expression(Todo.can_edit, func.coalesce(editable, False)),
            joinedload(Todo.category),
            selectinload(Todo.tags),
            joinedload(Todo.subtasks).joinedload(Todo.category),
            joinedload(Todo.subtasks).selectinload(Todo.tags),
        )
        .execution_options(populate_existing=True)
    )
    if not actor.allows("categories:read"):
        statement = statement.options(with_loader_criteria(Category, False))
    return statement


def get_viewable_todo_or_404(todo_id: int, actor: Actor, db: Session) -> Todo:
    todo = db.scalars(visible_todos(actor).where(Todo.id == todo_id)).unique().one_or_none()
    if todo is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Todo not found")
    return todo


def get_editable_todo_or_404(todo_id: int, actor: Actor, db: Session) -> Todo:
    todo = get_viewable_todo_or_404(todo_id, actor, db)
    if not db.scalar(select(Todo.id).where(
        Todo.id == todo_id, todo_access_filter(actor.user, edit=True), actor.todo_filter(edit=True)
    )):
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Edit permission is required for this TODO")
    return todo


def get_or_create_tags(tag_names: list[str], db: Session) -> list[Tag]:
    if not tag_names:
        return []

    existing_tags = {
        tag.name: tag for tag in db.scalars(select(Tag).where(Tag.name.in_(tag_names)))
    }
    tags: list[Tag] = []
    for tag_name in tag_names:
        tag = existing_tags.get(tag_name)
        if tag is None:
            tag = Tag(name=tag_name)
            db.add(tag)
        tags.append(tag)
    return tags


def validate_category(category_id: int | None, db: Session) -> None:
    if category_id is not None:
        get_category_or_404(category_id, db)


def validate_todo_schedule(start_at, end_at) -> None:
    try:
        validate_schedule(start_at, end_at)
    except ValueError as error:
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_CONTENT, detail=str(error)) from error


def require_create(payload: TodoCreate, actor: Actor) -> None:
    actor.require("todos:create")
    if payload.completed:
        actor.require("todos:complete")
    if payload.parent_id is not None:
        actor.require("todos:read")
    else:
        actor.require_category(payload.category_id)


def insert_todo(payload: TodoCreate, actor: Actor, db: Session) -> Todo:
    require_create(payload, actor)
    current_user = actor.user
    if actor.key is None and payload.user_id is None:
        raise HTTPException(422, "user_id is required for login sessions")
    if payload.user_id is not None and payload.user_id != current_user.id:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="TODO user_id must match the authenticated user",
        )
    todo_data = payload.model_dump(exclude={"images"})
    todo_data["user_id"] = current_user.id
    if payload.parent_id is not None:
        parent = get_editable_todo_or_404(payload.parent_id, actor, db)
        if parent.parent_id is not None:
            raise HTTPException(422, "Subtasks cannot have subtasks")
        if payload.category_id is not None and payload.category_id != parent.category_id:
            raise HTTPException(422, "Subtasks inherit their parent's category")
        todo_data.update(
            user_id=parent.user_id,
            category_id=parent.category_id,
            sort_order=parent.subtasks[-1].sort_order + 1 if parent.subtasks else 0,
        )
        if not payload.completed and parent.completed:
            actor.require("todos:complete")
            before = state(parent)
            parent.completed = False
            record_changes(db, actor, parent, before)
    elif payload.category_id is not None:
        require_category_editor(payload.category_id, current_user, db)
    todo_data["images"] = [store_image(db, data) for data in payload.images]
    tag_names = todo_data.pop("tags")
    todo = Todo(**todo_data, tags=get_or_create_tags(tag_names, db))
    db.add(todo)
    db.flush()
    record(db, actor, todo, "create")
    db.flush()
    return todo


@router.post("", response_model=TodoRead | dict[str, int], status_code=status.HTTP_201_CREATED)
def create_todo(payload: TodoCreate, actor: CurrentActor, db: DbSession, request_key: RequestKey = None) -> Todo | dict:
    request = prepare_request(db, actor, request_key, payload, todo_access_filter(actor.user))
    if request and request.results:
        require_create(payload, actor)
        todo_id = request.results[0]["id"]
    else:
        todo = insert_todo(payload, actor, db)
        todo_id = todo.id
        commit_todos(db, request, [todo])
    if not actor.allows("todos:read"):
        return {"id": todo_id}
    return get_viewable_todo_or_404(todo_id, actor, db)


@router.get("", response_model=list[TodoRead])
def list_todos(actor: CurrentActor, db: DbSession, filters: Annotated[TodoQuery, Query()]) -> list[Todo]:
    actor.require("todos:read")
    return list(db.scalars(filters.apply(visible_todos(actor))).unique())


@router.post("/batch", response_model=list[dict[str, int]])
def batch_todos(payload: TodoBatch, actor: CurrentActor, db: DbSession, request_key: RequestKey = None):
    """Apply 1–50 creates or updates in order, atomically. Use completed=true to finish a task."""
    request = prepare_request(db, actor, request_key, payload, todo_access_filter(actor.user))
    if request and request.results:
        for item in payload.items:
            if isinstance(item, BatchCreate):
                require_create(item.data, actor)
            else:
                require_update(item.data, actor)
        return [{"id": result["id"]} for result in request.results]

    todos = []
    for index, item in enumerate(payload.items):
        try:
            if isinstance(item, BatchCreate):
                todo = insert_todo(item.data, actor, db)
            else:
                todo = apply_update(item.id, item.data, actor, db)
            todos.append(todo)
        except HTTPException as error:
            raise HTTPException(error.status_code, {"index": index, "detail": error.detail}) from error
    commit_todos(db, request, todos)
    return [{"id": todo.id} for todo in todos]


@router.get("/{todo_id}", response_model=TodoRead)
def get_todo(todo_id: int, actor: CurrentActor, db: DbSession) -> Todo:
    actor.require("todos:read")
    return get_viewable_todo_or_404(todo_id, actor, db)


@router.get("/{todo_id}/images/{image_id}", response_class=Response)
def get_image(todo_id: int, image_id: int, actor: CurrentActor, db: DbSession) -> Response:
    todo = get_todo(todo_id, actor, db)
    for image in todo.images:
        if image.id == image_id:
            return image_response(image)
    raise HTTPException(404, "Image not found")


@router.patch("/{todo_id}", response_model=TodoRead)
def update_todo(todo_id: int, payload: TodoUpdate, actor: CurrentActor, db: DbSession) -> Todo:
    apply_update(todo_id, payload, actor, db)
    db.commit()
    return get_viewable_todo_or_404(todo_id, actor, db)


def require_update(payload: TodoUpdate, actor: Actor) -> None:
    fields = payload.model_fields_set
    if "completed" in fields or payload.complete_subtasks:
        actor.require("todos:complete")
    if "category_id" in fields:
        actor.require("todos:move")
        actor.require_category(payload.category_id)
    if fields - {"completed", "complete_subtasks", "category_id"} or not fields:
        actor.require("todos:update")
    actor.require("todos:read")


def apply_update(todo_id: int, payload: TodoUpdate, actor: Actor, db: Session) -> Todo:
    current_user = actor.user
    require_update(payload, actor)
    todo = get_editable_todo_or_404(todo_id, actor, db)
    originals = {item: state(item) for item in [todo, *todo.subtasks]}
    changes = payload.model_dump(exclude_unset=True, exclude={"complete_subtasks", "subtask_ids"})
    if payload.complete_subtasks and (todo.parent_id is not None or payload.completed is not True):
        raise HTTPException(422, "Only a parent being completed can complete its subtasks")
    if payload.subtask_ids is not None:
        if todo.parent_id is not None:
            raise HTTPException(422, "Subtasks cannot have subtasks")
        positions = {child_id: i for i, child_id in enumerate(payload.subtask_ids)}
        if len(positions) != len(payload.subtask_ids) or positions.keys() != {s.id for s in todo.subtasks}:
            raise HTTPException(409, "Subtask list changed or invalid, refresh and try again")
        for child in todo.subtasks:
            child.sort_order = positions[child.id]
    if payload.completed is True:
        for child in todo.subtasks:
            if not child.completed and not payload.complete_subtasks:
                raise HTTPException(409, "Confirm completion of remaining subtasks")
            child.completed = True
    elif payload.completed is False and todo.parent_id is not None:
        parent = db.get(Todo, todo.parent_id)
        originals[parent] = state(parent)
        parent.completed = False
    if changes.get("title") is None and "title" in changes:
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_CONTENT, detail="Title cannot be null")
    if changes.get("completed") is None and "completed" in changes:
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_CONTENT, detail="Completed cannot be null")
    if "category_id" in changes:
        if actor.key and changes["category_id"] is None and todo.user_id != current_user.id:
            raise HTTPException(403, "Cannot move a shared task into another user's private space")
        if todo.parent_id is not None:
            raise HTTPException(422, "Subtasks inherit their parent's category")
        validate_category(changes["category_id"], db)
        if changes["category_id"] is not None:
            require_category_editor(changes["category_id"], current_user, db)
        for child in todo.subtasks:
            child.category_id = changes["category_id"]
    if "images" in changes:
        images = changes.pop("images")
        keep = [value for value in images if isinstance(value, int)]
        retained = [image for image in todo.images if image.id in keep]
        if len(retained) != len(keep):
            raise HTTPException(422, "Unknown or duplicate image ID")
        for image in todo.images:
            if image.id not in keep:
                remove_image(db, image)
        added = [store_image(db, data) for data in images if isinstance(data, str)]
        if added or len(retained) != len(todo.images):
            todo.images = retained + added
            # Relationship changes alone do not trigger the todo column's onupdate.
            todo.updated_at = datetime.now(timezone.utc)
            db.flush()  # Assign IDs before recording the change.
    if "tags" in changes:
        todo.tags = get_or_create_tags(changes.pop("tags") or [], db)

    start_at = changes.get("scheduled_start_at", todo.scheduled_start_at)
    end_at = changes.get("scheduled_end_at", todo.scheduled_end_at)
    validate_todo_schedule(start_at, end_at)

    for field, value in changes.items():
        setattr(todo, field, value)

    for item, original in originals.items():
        record_changes(db, actor, item, original)
    db.flush()
    return todo


@router.delete("/{todo_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_todo(todo_id: int, actor: CurrentActor, db: DbSession) -> Response:
    actor.require("todos:delete")
    todo = get_editable_todo_or_404(todo_id, actor, db)
    for item in [*todo.subtasks, todo]:
        actor.check_related(item)
        for image in item.images:
            remove_image(db, image)
        record(db, actor, item, "delete")
    db.delete(todo)
    db.commit()
    return Response(status_code=status.HTTP_204_NO_CONTENT)
