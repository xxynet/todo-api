from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Query, Response, status
from sqlalchemy import or_, select
from sqlalchemy.orm import Session, joinedload, selectinload, with_expression

from app.api.auth import get_current_user
from app.api.categories import get_category_or_404, require_category_editor
from app.api.users import is_admin
from app.database import get_db
from app.models import CategoryPermission, Tag, Todo, User
from app.schemas import TodoCreate, TodoRead, TodoUpdate, validate_schedule

router = APIRouter(prefix="/todos", tags=["todos"])
DbSession = Annotated[Session, Depends(get_db)]
CurrentUser = Annotated[User, Depends(get_current_user)]


def todo_access_filter(current_user: User, *, edit: bool = False):
    if is_admin(current_user):
        return or_(Todo.user_id == current_user.id, Todo.category_id.is_not(None))
    categories = select(CategoryPermission.category_id).where(CategoryPermission.user_id == current_user.id)
    if edit:
        categories = categories.where(CategoryPermission.role == "edit")
    return or_(Todo.user_id == current_user.id, Todo.category_id.in_(categories))


def visible_todos(current_user: User):
    return (
        select(Todo)
        .where(todo_access_filter(current_user))
        .options(
            with_expression(Todo.can_edit, todo_access_filter(current_user, edit=True)),
            joinedload(Todo.category),
            selectinload(Todo.tags),
            joinedload(Todo.subtasks).joinedload(Todo.category),
            joinedload(Todo.subtasks).selectinload(Todo.tags),
        )
        .execution_options(populate_existing=True)
    )


def get_viewable_todo_or_404(todo_id: int, current_user: User, db: Session) -> Todo:
    todo = db.scalars(visible_todos(current_user).where(Todo.id == todo_id)).unique().one_or_none()
    if todo is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Todo not found")
    return todo


def get_editable_todo_or_404(todo_id: int, current_user: User, db: Session) -> Todo:
    # Serialize SQLite writes before reading the family, including concurrent category moves.
    if db.get_bind().dialect.name == "sqlite":
        connection = db.connection()
        if not connection.connection.driver_connection.in_transaction:
            connection.exec_driver_sql("BEGIN IMMEDIATE")
    todo = get_viewable_todo_or_404(todo_id, current_user, db)
    if not todo.can_edit:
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


@router.post("", response_model=TodoRead, status_code=status.HTTP_201_CREATED)
def create_todo(payload: TodoCreate, current_user: CurrentUser, db: DbSession) -> Todo:
    if payload.user_id != current_user.id:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="TODO user_id must match the authenticated user",
        )
    todo_data = payload.model_dump()
    if payload.parent_id is not None:
        parent = get_editable_todo_or_404(payload.parent_id, current_user, db)
        if parent.parent_id is not None:
            raise HTTPException(422, "Subtasks cannot have subtasks")
        if payload.category_id is not None and payload.category_id != parent.category_id:
            raise HTTPException(422, "Subtasks inherit their parent's category")
        todo_data.update(
            user_id=parent.user_id,
            category_id=parent.category_id,
            sort_order=parent.subtasks[-1].sort_order + 1 if parent.subtasks else 0,
        )
        if not payload.completed:
            parent.completed = False
    elif payload.category_id is not None:
        require_category_editor(payload.category_id, current_user, db)
    tag_names = todo_data.pop("tags")
    todo = Todo(**todo_data, tags=get_or_create_tags(tag_names, db))
    db.add(todo)
    db.commit()
    return get_viewable_todo_or_404(todo.id, current_user, db)


@router.get("", response_model=list[TodoRead])
def list_todos(
    current_user: CurrentUser,
    db: DbSession,
    completed: Annotated[bool | None, Query()] = None,
    category_id: Annotated[int | None, Query()] = None,
    offset: Annotated[int, Query(ge=0)] = 0,
    limit: Annotated[int, Query(ge=1, le=100)] = 50,
) -> list[Todo]:
    statement = (
        visible_todos(current_user)
        .where(Todo.parent_id.is_(None))
        .order_by(Todo.created_at.desc(), Todo.id.desc())
        .offset(offset).limit(limit)
    )
    if completed is not None:
        statement = statement.where(Todo.completed == completed)
    if category_id is not None:
        statement = statement.where(Todo.category_id == category_id)
    return list(db.scalars(statement).unique())


@router.get("/{todo_id}", response_model=TodoRead)
def get_todo(todo_id: int, current_user: CurrentUser, db: DbSession) -> Todo:
    return get_viewable_todo_or_404(todo_id, current_user, db)


@router.patch("/{todo_id}", response_model=TodoRead)
def update_todo(todo_id: int, payload: TodoUpdate, current_user: CurrentUser, db: DbSession) -> Todo:
    todo = get_editable_todo_or_404(todo_id, current_user, db)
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
        parent.completed = False
    if changes.get("title") is None and "title" in changes:
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_CONTENT, detail="Title cannot be null")
    if changes.get("completed") is None and "completed" in changes:
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_CONTENT, detail="Completed cannot be null")
    if "category_id" in changes:
        if todo.parent_id is not None:
            raise HTTPException(422, "Subtasks inherit their parent's category")
        validate_category(changes["category_id"], db)
        if changes["category_id"] is not None:
            require_category_editor(changes["category_id"], current_user, db)
        for child in todo.subtasks:
            child.category_id = changes["category_id"]
    if "tags" in changes:
        todo.tags = get_or_create_tags(changes.pop("tags"), db)

    start_at = changes.get("scheduled_start_at", todo.scheduled_start_at)
    end_at = changes.get("scheduled_end_at", todo.scheduled_end_at)
    validate_todo_schedule(start_at, end_at)

    for field, value in changes.items():
        setattr(todo, field, value)

    db.commit()
    return get_viewable_todo_or_404(todo.id, current_user, db)


@router.delete("/{todo_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_todo(todo_id: int, current_user: CurrentUser, db: DbSession) -> Response:
    todo = get_editable_todo_or_404(todo_id, current_user, db)
    db.delete(todo)
    db.commit()
    return Response(status_code=status.HTTP_204_NO_CONTENT)
