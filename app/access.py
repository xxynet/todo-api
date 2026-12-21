"""Authentication and policy shared by the explicitly key-enabled routes."""
from dataclasses import dataclass
from time import time
from typing import Annotated

from fastapi import Depends, HTTPException, Request
from fastapi.security import HTTPAuthorizationCredentials
from sqlalchemy import or_, select
from sqlalchemy.orm import Session

from app.api.auth import DbSession, authentication_error, bearer_security, get_access_token
from app.models import AccessKey, Todo, User
from app.security import hash_token


def serialize_write(db: Session) -> None:
    # Read credentials, permissions and affected families under the same SQLite write lock.
    if db.get_bind().dialect.name == "sqlite":
        connection = db.connection()
        if not connection.connection.driver_connection.in_transaction:
            connection.exec_driver_sql("BEGIN IMMEDIATE")


@dataclass(frozen=True)
class Actor:
    user: User
    key: AccessKey | None = None

    def snapshot(self) -> dict:
        if self.key:
            return dict(type="access_key", id=self.key.id, name=self.key.name, user_id=self.user.id)
        return dict(type="user", id=self.user.id, name=self.user.nickname, user_id=self.user.id)

    def allows(self, permission: str) -> bool:
        return self.key is None or permission in self.key.permissions

    def require(self, permission: str) -> None:
        if not self.allows(permission):
            raise HTTPException(403, f"Missing permission: {permission}")

    def require_category(self, category_id: int | None) -> None:
        key = self.key
        if key is None:
            return
        if category_id is None:
            allowed = key.allow_uncategorized
        else:
            allowed = key.category_ids is None or category_id in key.category_ids
        if not allowed:
            raise HTTPException(403, "Category outside key scope")

    def todo_filter(self, *, edit: bool = False):
        key = self.key
        if not key:
            return True
        categories = Todo.category_id.is_not(None) if key.category_ids is None else Todo.category_id.in_(key.category_ids)
        if key.allow_uncategorized:
            categories = or_(categories, Todo.category_id.is_(None))
        if not key.allow_shared or (edit and key.write_scope == "owned"):
            categories &= Todo.user_id == self.user.id
        if edit and key.write_scope == "created_by_self":
            categories &= (Todo.created_by["type"].as_string() == "access_key") & (
                Todo.created_by["id"].as_integer() == key.id
            )
        return categories

    def check_related(self, item: Todo) -> None:
        # Children share their parent's owner and category, but not necessarily its creator.
        if self.key and self.key.write_scope == "created_by_self":
            source = item.created_by or {}
            if source.get("type") != "access_key" or source.get("id") != self.key.id:
                raise HTTPException(403, "Related task outside key scope")


def get_actor(
    request: Request,
    credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(bearer_security)],
    db: DbSession,
) -> Actor:
    writing = request.method != "GET"
    if writing:
        serialize_write(db)
    if not credentials or not credentials.credentials.startswith("todo_ak_"):
        return Actor(get_access_token(credentials, db).user)
    key = db.scalar(select(AccessKey).where(AccessKey.token_hash == hash_token(credentials.credentials)))
    now = int(time())
    if not key or not key.enabled or key.revoked_at or (key.expires_at is not None and key.expires_at <= now):
        raise authentication_error("Invalid or expired access key")
    if key.last_used_at != now:
        key.last_used_at = now
        if not writing:
            db.commit()
    return Actor(key.user, key)


CurrentActor = Annotated[Actor, Depends(get_actor)]
