from datetime import datetime, timezone
from typing import Literal

from pydantic import BaseModel, Field, field_validator, model_validator
from sqlalchemy import func, or_

from app.models import Tag, Todo
from app.schemas import normalize_tag_names, utc_naive


class TodoQuery(BaseModel):
    completed: bool | None = None
    category_id: int | None = None
    level: Literal["parent", "subtask"] = "parent"
    q: str | None = Field(None, max_length=200, description="Literal substring in title or description")
    tags: list[str] = Field(default_factory=list, max_length=20, description="Repeat tags for multiple names")
    tag_mode: Literal["all", "any"] = "all"
    range_from: datetime | None = Field(None, description="Inclusive lower bound for schedule overlap (UTC)")
    range_before: datetime | None = Field(None, description="Exclusive upper bound for schedule overlap (UTC)")
    scheduled: bool | None = None
    overdue: bool | None = Field(None, description="Incomplete with a scheduled end in the past")
    sort_by: Literal["created_at", "updated_at", "scheduled_start_at", "scheduled_end_at", "title"] = "created_at"
    order: Literal["asc", "desc"] = "desc"
    offset: int = Field(0, ge=0)
    limit: int = Field(50, ge=1, le=100)

    _utc = field_validator("range_from", "range_before")(utc_naive)
    _tags = field_validator("tags")(normalize_tag_names)

    @model_validator(mode="after")
    def check_range(self):
        if self.range_from and self.range_before and self.range_from >= self.range_before:
            raise ValueError("range_from must be earlier than range_before")
        return self

    def apply(self, statement):
        statement = statement.where(Todo.parent_id.is_(None) if self.level == "parent" else Todo.parent_id.is_not(None))
        if self.completed is not None:
            statement = statement.where(Todo.completed == self.completed)
        if self.category_id is not None:
            statement = statement.where(Todo.category_id == self.category_id)
        if self.q and (term := self.q.strip()):
            statement = statement.where(or_(
                Todo.title.icontains(term, autoescape=True),
                Todo.description.icontains(term, autoescape=True),
            ))
        if self.tags:
            tags = [func.lower(name) for name in self.tags]
            if self.tag_mode == "any":
                statement = statement.where(Todo.tags.any(func.lower(Tag.name).in_(tags)))
            else:
                for tag in tags:
                    statement = statement.where(Todo.tags.any(func.lower(Tag.name) == tag))
        start, end = Todo.scheduled_start_at, Todo.scheduled_end_at
        if self.scheduled is not None:
            statement = statement.where(start.is_not(None) if self.scheduled else start.is_(None))
        if self.range_from:
            statement = statement.where(or_(start >= self.range_from, end > self.range_from))
        if self.range_before:
            statement = statement.where(start < self.range_before)
        if self.overdue is not None:
            late = (~Todo.completed) & end.is_not(None) & (end < datetime.now(timezone.utc).replace(tzinfo=None))
            statement = statement.where(late if self.overdue else ~late)
        column = getattr(Todo, self.sort_by)
        primary = column.asc() if self.order == "asc" else column.desc()
        tie = Todo.id.asc() if self.order == "asc" else Todo.id.desc()
        return statement.order_by(primary.nulls_last(), tie).offset(self.offset).limit(self.limit)
