import asyncio
import logging
import socket
from ipaddress import ip_address
from typing import Literal
from datetime import datetime, timedelta, timezone

import httpx
from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field, SecretStr, field_validator
from sqlalchemy import ForeignKey, UniqueConstraint, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Mapped, mapped_column, relationship
from sqlalchemy.orm.exc import StaleDataError

from app.api.auth import CurrentUser, DbSession

from app.database import Base, SessionLocal
from app.models import Todo

router = APIRouter(prefix="/users/me/notifications", tags=["notifications"])
logger = logging.getLogger(__name__)


def now_utc():
    return datetime.now(timezone.utc).replace(tzinfo=None)


DEFAULT_SERVER = "https://ntfy.sh"


class Credential(Base):
    __tablename__ = "notification_credentials"
    channel_id: Mapped[int] = mapped_column(ForeignKey("notification_channels.id", ondelete="CASCADE"), primary_key=True)
    token: Mapped[str]


class Channel(Base):
    __tablename__ = "notification_channels"
    __table_args__ = (UniqueConstraint("user_id", "provider", "destination"), {"sqlite_autoincrement": True})
    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str]
    provider: Mapped[str]
    user_id: Mapped[str] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    enabled: Mapped[bool]
    address: Mapped[str] = mapped_column("destination")

    credential: Mapped[Credential | None] = relationship(lazy="joined", cascade="all, delete-orphan", single_parent=True)

    @property
    def has_token(self):
        return self.credential is not None

    @property
    def server(self):
        return self.address.rpartition("/")[0] or DEFAULT_SERVER

    @property
    def destination(self):
        return self.address.rpartition("/")[2]

    deadline: Mapped[bool]
    show_description: Mapped[bool]
    english: Mapped[bool]
    since: Mapped[datetime]


class Delivery(Base):
    __tablename__ = "channel_deliveries"
    channel_id: Mapped[int] = mapped_column(ForeignKey("notification_channels.id", ondelete="CASCADE"), primary_key=True)
    todo_id: Mapped[int] = mapped_column(ForeignKey("todos.id", ondelete="CASCADE"), primary_key=True)
    due: Mapped[datetime] = mapped_column(primary_key=True)
    attempts: Mapped[int] = mapped_column(default=0)
    retry_at: Mapped[datetime | None]
    __mapper_args__ = {"version_id_col": attempts, "version_id_generator": False}


class Preferences(BaseModel):
    name: str = Field(min_length=1, max_length=60, pattern=r"\S")
    provider: Literal["ntfy"]
    enabled: bool = True
    server: str = DEFAULT_SERVER
    destination: str = Field(pattern=r"^[a-zA-Z0-9_-]{1,64}$")
    deadline: bool = False
    show_description: bool = False
    english: bool = False


class ChannelInput(Preferences):
    token: SecretStr | None = None
    channel_id: int | None = None

    @field_validator("server")
    @classmethod
    def normalize(cls, value):
        try:
            url = httpx.URL(value.strip())
        except httpx.InvalidURL as exc:
            raise ValueError("Invalid URL") from exc
        if (url.scheme != "https" or not url.host or url.userinfo or url.query or url.fragment
                or "%" in url.host or "?" in value or "#" in value or "\\" in value):
            raise ValueError("Expected an HTTPS server URL")
        return str(url).rstrip("/")


class ChannelRead(Preferences):
    has_token: bool
    id: int


@router.get("")
def read_settings(user: CurrentUser, db: DbSession):
    rows = db.scalars(select(Channel).where(Channel.user_id == user.id).order_by(Channel.id))
    return {
            "channels": [ChannelRead.model_validate(row, from_attributes=True) for row in rows]}


def owned_channel(db, user, channel_id):
    row = db.get(Channel, channel_id)
    if not row or row.user_id != user.id:
        raise HTTPException(404, "Channel not found")
    return row


def save(db, row, data):
    token = resolve_token(row, data)
    if token:
        if row.credential:
            row.credential.token = token
        else:
            row.credential = Credential(token=token)
    else:
        row.credential = None
    if not row.enabled or row.destination != data.destination or row.server != data.server:
        row.since = now_utc()
    address = f"{data.server}/{data.destination}"
    if data.server == DEFAULT_SERVER:
        existing = db.scalar(select(Channel.id).where(
            Channel.user_id == row.user_id, Channel.provider == data.provider,
            Channel.address == data.destination
        ))
        if existing and existing != row.id:
            raise HTTPException(409, "Duplicate destination")
    row.address = address
    for key, value in data.model_dump(exclude={"server", "destination", "token", "channel_id"}).items():
        setattr(row, key, value)
    try:
        db.commit()
    except IntegrityError as exc:
        db.rollback()
        raise HTTPException(409, "Duplicate destination") from exc
    return ChannelRead.model_validate(row, from_attributes=True)


@router.post("")
def create_channel(data: ChannelInput, user: CurrentUser, db: DbSession):
    row = Channel(user_id=user.id)
    db.add(row)
    return save(db, row, data)


@router.put("/{channel_id}")
def update_channel(channel_id: int, data: ChannelInput, user: CurrentUser, db: DbSession):
    return save(db, owned_channel(db, user, channel_id), data)


@router.delete("/{channel_id}", status_code=204)
def delete_channel(channel_id: int, user: CurrentUser, db: DbSession):
    db.delete(owned_channel(db, user, channel_id))
    db.commit()


def resolve_token(row, data):
    if data.token is not None:
        token = data.token.get_secret_value()
        if token and (not token.isascii() or not token.isprintable() or " " in token):
            raise HTTPException(422, "Invalid token")
        return token
    if row and row.credential and row.server == data.server:
        return row.credential.token
    return None


async def publish(token: str | None, server: str, topic: str, message: str):
    url = httpx.URL(server + "/")
    if url.scheme != "https" or url.userinfo:
        raise httpx.RequestError("Invalid ntfy server")
    try:
        addresses = [ip_address(item[4][0]) for item in await asyncio.to_thread(
            socket.getaddrinfo, url.raw_host.decode(), url.port or 443, type=socket.SOCK_STREAM
        )]
    except (OSError, UnicodeError) as exc:
        raise httpx.RequestError("Cannot resolve ntfy host") from exc
    if not addresses or any(not addr.is_global or addr.is_multicast or addr.is_reserved
                            or getattr(addr, "ipv4_mapped", None) for addr in addresses):
        raise httpx.RequestError("Expected public ntfy host")
    # Pin the connection to a checked address while preserving TLS and HTTP identity.
    headers = {"Host": url.netloc.decode()}
    if token:
        headers["Authorization"] = f"Bearer {token}"
    async with httpx.AsyncClient(timeout=SEND_TIMEOUT, follow_redirects=False, trust_env=False) as client:
        async with client.stream("POST", url.copy_with(host=str(addresses[0])), headers=headers,
                        extensions={"sni_hostname": url.raw_host.decode()},
                        json={"topic": topic, "message": message, "title": "Todo"},
                        ) as result:
            result.raise_for_status()


SENDERS = {"ntfy": publish}
SEND_TIMEOUT = 6
MAX_IN_FLIGHT = 8


async def send(provider, token, server, topic, message):
    try:
        await asyncio.wait_for(SENDERS[provider](token, server, topic, message), SEND_TIMEOUT)
    except asyncio.TimeoutError as exc:
        raise httpx.TimeoutException("Notification delivery timed out") from exc


def test_token(data: ChannelInput, user: CurrentUser, db: DbSession):
    row = owned_channel(db, user, data.channel_id) if data.channel_id is not None else None
    token = resolve_token(row, data)
    # End the read-only auth/channel transaction before waiting on ntfy.
    db.rollback()
    return token


@router.post("/test")
async def test_notification(data: ChannelInput, token: str | None = Depends(test_token)):
    try:
        message = "Test notification" if data.english else "测试通知"
        await send(data.provider, token, data.server, data.destination, message)
    except httpx.HTTPError as exc:
        raise HTTPException(502, "ntfy delivery failed") from exc


def pending_channels(factory):
    now = now_utc()
    cutoff = now - timedelta(minutes=30)
    with factory() as db:
        events = set()
        for field in (Todo.scheduled_start_at, Todo.scheduled_end_at):
            query = select(Todo.id, field, Channel.id).join(Channel, Todo.user_id == Channel.user_id).outerjoin(
                Delivery, (Delivery.channel_id == Channel.id) & (Delivery.todo_id == Todo.id) & (Delivery.due == field)
            ).where(
                Delivery.channel_id.is_(None) | ((Delivery.retry_at <= now) & (Delivery.attempts < 3)),
                Channel.enabled, ~Todo.completed, field.between(cutoff, now), field >= Channel.since
            )
            if field is Todo.scheduled_end_at:
                query = query.where(Channel.deadline)
            events.update(db.execute(query).all())

    channels = {}
    for todo_id, due, channel_id in sorted(events, key=lambda event: event[1]):
        channels.setdefault(channel_id, []).append((todo_id, due))
    return channels


def claim(factory, channel_id, todo_id, due):
    with factory() as db:
        now = now_utc()
        todo = db.get(Todo, todo_id)
        if not todo or todo.completed or due < now - timedelta(minutes=30):
            return
        prefs = db.get(Channel, channel_id)
        if not prefs or prefs.user_id != todo.user_id or not prefs.enabled or due < prefs.since:
            return
        token = prefs.credential.token if prefs.credential else None
        if due == todo.scheduled_start_at:
            message = "Todo starts now" if prefs.english else "待办开始提醒"
        elif prefs.deadline and due == todo.scheduled_end_at:
            message = "Todo due" if prefs.english else "待办截止提醒"
        else:
            return
        message += " · " + todo.title
        if prefs.show_description and (description := (todo.description or "").strip()):
            message += "\n" + description
            # Leave room for a UTF-8 ellipsis in long ntfy messages.
            encoded = message.encode("utf-8")
            if len(encoded) > 4096:
                message = encoded[:4093].decode("utf-8", errors="ignore") + "…"
        delivery = db.get(Delivery, (channel_id, todo_id, due))
        if delivery is None:
            delivery = Delivery(channel_id=channel_id, todo_id=todo_id, due=due, attempts=0)
            db.add(delivery)
        elif not delivery.retry_at or delivery.retry_at > now or delivery.attempts >= 3:
            return
        delivery.attempts += 1
        delivery.retry_at = now_utc() + timedelta(minutes=1)
        try:
            db.commit()
        except (IntegrityError, StaleDataError):
            db.rollback()
            return
        return prefs.provider, token, prefs.server, prefs.destination, message, delivery.attempts


def mark_sent(factory, channel_id, todo_id, due, attempt):
    with factory() as db:
        delivery = db.get(Delivery, (channel_id, todo_id, due))
        if delivery and delivery.attempts == attempt:
            delivery.retry_at = None
            try:
                db.commit()
            except StaleDataError:
                db.rollback()  # Channel or todo removed while sending.


async def dispatch(factory, channel_id, events, slots):
    for todo_id, due in events:
        async with slots:
            try:
                request = await asyncio.to_thread(claim, factory, channel_id, todo_id, due)
                if request is None:
                    continue
                provider, token, server, topic, message, attempt = request
                await send(provider, token, server, topic, message)
                await asyncio.to_thread(mark_sent, factory, channel_id, todo_id, due, attempt)
            except Exception:
                logger.exception("Notification failed for channel %s, todo %s", channel_id, todo_id)


async def scan(factory, active, slots):
    channels = await asyncio.to_thread(pending_channels, factory)
    for channel_id, events in channels.items():
        if channel_id not in active:
            task = asyncio.create_task(dispatch(factory, channel_id, events, slots))
            active[channel_id] = task
            task.add_done_callback(lambda _, key=channel_id: active.pop(key, None))


async def run_notifications():
    active = {}
    slots = asyncio.Semaphore(MAX_IN_FLIGHT)
    try:
        while True:
            await asyncio.sleep(15)
            try:
                await scan(SessionLocal, active, slots)
            except Exception:
                logger.exception("Notification scan failed")
    finally:
        for task in active.values():
            task.cancel()
        await asyncio.gather(*active.values(), return_exceptions=True)
