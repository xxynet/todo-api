import secrets
from time import time
from typing import Literal

from fastapi import APIRouter, HTTPException, Response
from pydantic import BaseModel, ConfigDict, Field, model_validator
from sqlalchemy import select

from app.access import CurrentActor, serialize_write
from app.api.auth import CurrentUser, DbSession
from app.api.categories import get_viewable_category_or_404
from app.models import AccessKey
from app.security import hash_token

router = APIRouter(tags=["access keys"])
Permission = Literal[
    "todos:read", "todos:create", "todos:update", "todos:complete",
    "todos:delete", "todos:move", "categories:read",
]


class KeyPolicy(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True, from_attributes=True)

    name: str = Field(min_length=1, max_length=60)
    permissions: list[Permission] = Field(min_length=1, max_length=7)
    category_ids: list[int] | None = None
    allow_uncategorized: bool = False
    allow_shared: bool = False
    write_scope: Literal["all", "owned", "created_by_self"] = "created_by_self"

    @model_validator(mode="after")
    def validate_permissions(self):
        if "todos:read" not in self.permissions and set(self.permissions) - {"todos:create", "categories:read"}:
            raise ValueError("Editing existing tasks requires todos:read")
        return self


class KeyCreate(KeyPolicy):
    expires_in_days: int | None = Field(default=90, ge=1, le=365)


class KeyRead(KeyPolicy):
    id: int
    prefix: str
    enabled: bool
    created_at: int
    expires_at: int | None
    last_used_at: int | None
    revoked_at: int | None


class KeyIssued(KeyRead):
    secret: str


def owned_key(key_id: int, user: CurrentUser, db: DbSession) -> AccessKey:
    serialize_write(db)
    key = db.get(AccessKey, key_id)
    if key is None or key.user_id != user.id:
        raise HTTPException(404, "Access key not found")
    return key


def set_policy(key: AccessKey, policy: KeyPolicy, user: CurrentUser, db: DbSession):
    for category_id in policy.category_ids or []:
        get_viewable_category_or_404(category_id, user, db)
    for field in KeyPolicy.model_fields:
        setattr(key, field, getattr(policy, field))


def issue(key: AccessKey, db: DbSession, response: Response) -> KeyIssued:
    secret = "todo_ak_" + secrets.token_urlsafe(32)
    key.token_hash = hash_token(secret)
    key.prefix = secret[:16]
    db.commit()
    response.headers["Cache-Control"] = "no-store"
    return KeyIssued(**KeyRead.model_validate(key).model_dump(), secret=secret)


@router.get("/access-keys", response_model=list[KeyRead])
def list_keys(user: CurrentUser, db: DbSession):
    return db.scalars(select(AccessKey).where(AccessKey.user_id == user.id).order_by(AccessKey.id.desc())).all()


@router.post("/access-keys", status_code=201)
def create_key(payload: KeyCreate, user: CurrentUser, db: DbSession, response: Response) -> KeyIssued:
    serialize_write(db)
    now = int(time())
    days = payload.expires_in_days
    key = AccessKey(user_id=user.id, created_at=now, expires_at=now + days * 86400 if days else None)
    set_policy(key, payload, user, db)
    db.add(key)
    return issue(key, db, response)


@router.put("/access-keys/{key_id}", response_model=KeyRead)
def edit_key(key_id: int, payload: KeyPolicy, user: CurrentUser, db: DbSession):
    key = owned_key(key_id, user, db)
    if key.revoked_at:
        raise HTTPException(409, "Key revoked")
    set_policy(key, payload, user, db)
    db.commit()
    return key


@router.post("/access-keys/{key_id}/rotate")
def rotate_key(key_id: int, user: CurrentUser, db: DbSession, response: Response) -> KeyIssued:
    key = owned_key(key_id, user, db)
    if key.revoked_at or (key.expires_at is not None and key.expires_at <= time()):
        raise HTTPException(409, "Key revoked or expired")
    return issue(key, db, response)


@router.post("/access-keys/{key_id}/{action}", response_model=KeyRead)
def change_state(key_id: int, action: Literal["pause", "resume", "revoke"], user: CurrentUser, db: DbSession):
    key = owned_key(key_id, user, db)
    if key.revoked_at:
        raise HTTPException(409, "Key revoked")
    key.enabled = action == "resume"
    if action == "revoke":
        key.revoked_at = int(time())
    db.commit()
    return key


@router.delete("/access-keys/{key_id}", status_code=204)
def delete_key(key_id: int, user: CurrentUser, db: DbSession):
    db.delete(owned_key(key_id, user, db))
    db.commit()


@router.get("/auth/whoami")
def whoami(actor: CurrentActor):
    if actor.key:
        return {**actor.snapshot(), **KeyPolicy.model_validate(actor.key).model_dump(), "expires_at": actor.key.expires_at}
    return actor.snapshot()
