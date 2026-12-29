import base64
from datetime import date, datetime, timezone
from typing import Annotated, Literal

from pydantic import AfterValidator, BaseModel, ConfigDict, Field, field_validator, model_validator


def validate_image(value: str) -> str:
    header, _, data = value.partition(",")
    signatures = {
        "data:image/png;base64": b"\x89PNG\r\n\x1a\n",
        "data:image/jpeg;base64": b"\xff\xd8\xff",
        "data:image/webp;base64": b"RIFF",
    }
    if header not in signatures:
        raise ValueError("Expected PNG, JPEG or WebP")
    raw = base64.b64decode(data, validate=True)
    if len(raw) > 2 * 1024 * 1024 or not raw.startswith(signatures[header]):
        raise ValueError("Invalid image signature or image exceeds 2 MiB")
    if header == "data:image/webp;base64" and raw[8:12] != b"WEBP":
        raise ValueError("Invalid WebP")
    return value


ImageData = Annotated[str, Field(max_length=2796230), AfterValidator(validate_image)]


def validate_schedule(start_at: datetime | None, end_at: datetime | None) -> None:
    if end_at is not None and start_at is None:
        raise ValueError("scheduled_start_at is required when scheduled_end_at is provided")
    if start_at is not None and end_at is not None:
        try:
            is_invalid_range = end_at < start_at
        except TypeError as error:
            raise ValueError("scheduled_start_at and scheduled_end_at must use compatible timezones") from error
        if is_invalid_range:
            raise ValueError("scheduled_end_at must not be earlier than scheduled_start_at")


def normalize_tag_names(tag_names: list[str]) -> list[str]:
    normalized_names: list[str] = []
    seen_names: set[str] = set()
    for tag_name in tag_names:
        normalized_name = tag_name.strip()
        if not normalized_name:
            raise ValueError("tag names must not be blank")
        if len(normalized_name) > 50:
            raise ValueError("tag names must not exceed 50 characters")
        deduplication_key = normalized_name.casefold()
        if deduplication_key not in seen_names:
            normalized_names.append(normalized_name)
            seen_names.add(deduplication_key)
    return normalized_names


def normalize_required_text(value: str, field_name: str) -> str:
    normalized_value = value.strip()
    if not normalized_value:
        raise ValueError(f"{field_name} must not be blank")
    return normalized_value


class UserCreate(BaseModel):
    id: str = Field(min_length=1, max_length=50, pattern=r"^[A-Za-z0-9_.-]+$")
    nickname: str = Field(min_length=1, max_length=100)
    password: str = Field(min_length=8, max_length=128)

    @field_validator("id")
    @classmethod
    def normalize_id(cls, value: str) -> str:
        return normalize_required_text(value, "id")

    @field_validator("nickname")
    @classmethod
    def normalize_nickname(cls, value: str) -> str:
        return normalize_required_text(value, "nickname")


class UserUpdate(BaseModel):
    nickname: str | None = Field(default=None, min_length=1, max_length=100)
    password: str | None = Field(default=None, min_length=8, max_length=128)

    @field_validator("nickname")
    @classmethod
    def normalize_nickname(cls, value: str | None) -> str | None:
        if value is None:
            return None
        return normalize_required_text(value, "nickname")


class AdminBootstrapCreate(UserCreate):
    role: Literal["admin"]


class SetupStatusRead(BaseModel):
    admin_provisioned: bool


class UserRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    nickname: str
    role: Literal["admin", "user"]
    created_at: datetime
    updated_at: datetime


class ActivityDayRead(BaseModel):
    date: date
    count: int


class UserActivityRead(BaseModel):
    days: list[ActivityDayRead]


class LoginRequest(BaseModel):
    user_id: str = Field(min_length=1, max_length=50)
    password: str = Field(min_length=1, max_length=128)


class TokenPairRead(BaseModel):
    access_token: str
    token_type: Literal["bearer"] = "bearer"
    expires_at: datetime
    refresh_token: str
    refresh_expires_at: datetime
    user: UserRead


class RefreshRequest(BaseModel):
    refresh_token: str = Field(min_length=1, max_length=255)


class CategoryCreate(BaseModel):
    name: str = Field(min_length=1, max_length=100)


class CategoryUpdate(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=100)


class CategoryRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    name: str
    created_at: datetime
    updated_at: datetime


class CategoryPermissionUpsert(BaseModel):
    role: Literal["view", "edit"]


class CategoryPermissionRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    category_id: int
    user_id: str
    role: Literal["view", "edit"]
    created_at: datetime


def utc_naive(value: datetime | None) -> datetime | None:
    # SQLite drops offsets. Store and compare UTC wall times like the web client.
    if value is None or value.tzinfo is None:
        return value
    return value.astimezone(timezone.utc).replace(tzinfo=None)


class TodoSchedule(BaseModel):
    scheduled_start_at: datetime | None = None
    scheduled_end_at: datetime | None = None

    _utc = field_validator("scheduled_start_at", "scheduled_end_at")(utc_naive)


class TodoCreate(TodoSchedule):
    parent_id: int | None = Field(default=None, gt=0)
    user_id: str | None = Field(default=None, min_length=1, max_length=50)
    title: str = Field(min_length=1, max_length=200)
    description: str | None = None
    images: list[ImageData] = Field(default_factory=list, max_length=4)
    completed: bool = False
    category_id: int | None = None
    tags: list[str] = Field(default_factory=list, max_length=20)

    @field_validator("user_id")
    @classmethod
    def normalize_user_id(cls, value: str | None) -> str | None:
        return normalize_required_text(value, "user_id") if value is not None else None

    @field_validator("tags")
    @classmethod
    def normalize_tags(cls, tag_names: list[str]) -> list[str]:
        return normalize_tag_names(tag_names)

    @model_validator(mode="after")
    def validate_time_range(self) -> "TodoCreate":
        validate_schedule(self.scheduled_start_at, self.scheduled_end_at)
        return self


class TodoUpdate(TodoSchedule):
    images: list[ImageData | Annotated[int, Field(strict=True, gt=0)]] = Field(default_factory=list, max_length=4)
    complete_subtasks: bool = False
    subtask_ids: list[int] | None = None
    title: str | None = Field(default=None, min_length=1, max_length=200)
    description: str | None = None
    completed: bool | None = None
    category_id: int | None = None
    tags: list[str] | None = Field(default=None, max_length=20)

    @field_validator("tags")
    @classmethod
    def normalize_tags(cls, tag_names: list[str] | None) -> list[str] | None:
        if tag_names is None:
            return None
        return normalize_tag_names(tag_names)


class ActorRead(BaseModel):
    type: str
    id: int | str
    name: str
    user_id: str


class TodoEventRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    todo_id: int
    history_id: str
    title: str
    actor: ActorRead
    action: str
    changes: dict
    occurred_at: int


class TodoItemRead(BaseModel):
    created_by: ActorRead | None
    updated_by: ActorRead | None
    history_id: str | None
    model_config = ConfigDict(from_attributes=True)

    id: int
    parent_id: int | None
    sort_order: int
    user_id: str
    title: str
    description: str | None
    image_ids: list[int]
    completed: bool
    category_id: int | None
    category: CategoryRead | None
    tags: list[str] = Field(validation_alias="tag_names")
    scheduled_start_at: datetime | None
    scheduled_end_at: datetime | None
    created_at: datetime
    updated_at: datetime


class TodoRead(TodoItemRead):
    can_edit: bool
    subtasks: list[TodoItemRead]


class BatchCreate(BaseModel, extra="forbid"):
    action: Literal["create"]
    data: TodoCreate


class BatchUpdate(BaseModel, extra="forbid"):
    action: Literal["update"]
    id: int = Field(gt=0)
    data: TodoUpdate

    @field_validator("data")
    @classmethod
    def require_changes(cls, value: TodoUpdate) -> TodoUpdate:
        if not value.model_fields_set:
            raise ValueError("Provide at least one update field")
        return value


class TodoBatch(BaseModel, extra="forbid"):
    items: list[Annotated[BatchCreate | BatchUpdate, Field(discriminator="action")]] = Field(
        min_length=1, max_length=50
    )
