import asyncio
from unittest.mock import AsyncMock
from datetime import timedelta

import httpx

from app import notifications as n
from app.database import initialize_database
from app.models import Todo
from tests.test_auth import login

PATH = "/api/v1/users/me/notifications"


def test_preferences(client, monkeypatch):
    sent = []
    monkeypatch.setitem(n.SENDERS, "ntfy", AsyncMock(side_effect=lambda *args: sent.append(args)))
    assert client.get(PATH).status_code == 401
    headers = {"Authorization": "Bearer " + login(client)["access_token"]}
    assert not client.get(PATH, headers=headers).json()["channels"]
    data = {"name":"Phone", "provider":"ntfy", "destination":"test_topic"}
    assert client.post(PATH, headers=headers, json={**data, "destination": "../x"}).status_code == 422
    assert client.post(PATH + "/test", headers=headers, json=data).is_success
    assert sent == [(None, "https://ntfy.sh", "test_topic", "测试通知")]
    assert not client.get(PATH, headers=headers).json()["channels"]
    row = client.post(PATH, headers=headers, json=data).json()
    assert row["show_description"] is False
    assert "show_title" not in row
    assert client.post(PATH, headers=headers, json=data).status_code == 409
    url = f"{PATH}/{row['id']}"
    assert not client.put(url, headers=headers, json={**data, "enabled": False}).json()["enabled"]
    assert client.delete(url, headers=headers).status_code == 204
    assert not client.get(PATH, headers=headers).json()["channels"]


def test_description_migration_preserves_channel_switches(client, test_db):
    headers = {"Authorization": "Bearer " + login(client)["access_token"]}
    data = {"name": "Phone", "provider": "ntfy"}
    rows = [
        client.post(PATH, headers=headers, json={**data, "destination": topic, "show_description": enabled}).json()
        for topic, enabled in (("first", True), ("second", False))
    ]
    engine = test_db.kw["bind"]
    with engine.begin() as connection:
        connection.exec_driver_sql("ALTER TABLE notification_channels RENAME COLUMN show_description TO show_title")
    initialize_database(engine)
    initialize_database(engine)
    assert client.get(PATH, headers=headers).json()["channels"] == rows


def test_notification_releases_connection_before_send(client, test_db, monkeypatch):
    headers = {"Authorization": "Bearer " + login(client)["access_token"]}
    data = {"name": "Phone", "provider": "ntfy", "destination": "test"}
    pool = test_db.kw["bind"].pool

    async def publish(token, server, topic, message):
        assert pool.checkedout() == 0

    monkeypatch.setitem(n.SENDERS, "ntfy", publish)
    assert client.post(PATH + "/test", headers=headers, json=data).is_success
    channel = client.post(PATH, headers=headers, json={**data, "token": "tk_demo"}).json()
    data["channel_id"] = channel["id"]
    assert client.post(PATH + "/test", headers=headers, json=data).is_success


def test_custom_server(client, monkeypatch):
    server = "https://push.example.org"
    calls = []
    monkeypatch.setattr(n.socket, "getaddrinfo", lambda *a, **kw: [(0,0,0,0,("1.1.1.1",443))])

    async def send(self, request, **kwargs):
        calls.append((request.headers["host"], request.headers.get("authorization")))
        assert request.url.host == "1.1.1.1"
        assert request.extensions["sni_hostname"] == request.headers["host"]
        return httpx.Response(200, request=request)

    monkeypatch.setattr(httpx.AsyncHTTPTransport, "handle_async_request", send)
    headers = {"Authorization": "Bearer " + login(client)["access_token"]}
    data = {"name": "Phone", "provider": "ntfy", "destination": "same"}
    for url in ["https://ntfy.sh", server]:
        payload = {**data, "server": url}
        if url == server:
            payload["token"] = "tk_demo"
        row = client.post(PATH, headers=headers, json=payload).json()
        assert row["server"] == url
        payload.pop("token", None)
        payload["channel_id"] = row["id"]
        assert client.post(PATH + "/test", headers=headers, json=payload).is_success
    for path in [PATH, PATH + "/test"]:
        assert client.post(path, headers=headers, json={**data, "server": "http://localhost"}).status_code == 422
    assert calls == [("ntfy.sh", None), ("push.example.org", "Bearer tk_demo")]
    payload["server"] = "https://other.example.org"
    assert client.post(PATH + "/test", headers=headers, json=payload).is_success
    assert calls[-1] == ("other.example.org", None)
    monkeypatch.setattr(n.socket, "getaddrinfo", lambda *a, **kw: [(0,0,0,0,("127.0.0.1",443))])
    assert client.post(PATH + "/test", headers=headers, json=payload).status_code == 502
    assert "tk_demo" not in client.get(PATH, headers=headers).text


async def dispatch_all(factory):
    active = {}
    await n.scan(factory, active, asyncio.Semaphore(n.MAX_IN_FLIGHT))
    await asyncio.gather(*active.values())


def test_dispatch(client, test_db, monkeypatch):
    now = n.now_utc()
    monkeypatch.setattr(n, "now_utc", lambda: now)
    sent = []

    async def publish(user_id, server, topic, message):
        sent.append((topic, message))
        if topic == "test" and sent.count((topic, message)) == 1:
            raise httpx.ConnectError("offline")

    monkeypatch.setitem(n.SENDERS, "ntfy", publish)
    with test_db() as db:
        db.add(n.Channel(user_id="admin", name="A", provider="ntfy", enabled=True, address="test", deadline=True,
                              english=True, show_description=False, since=now))
        db.add(n.Channel(user_id="admin", name="B", provider="ntfy", enabled=True, address="second",
                         deadline=False, english=True, show_description=True, since=now))
        for done in [True, False]:
            db.add(Todo(user_id="admin", title="Report", description="Draft", completed=done,
                        scheduled_start_at=now, scheduled_end_at=now + timedelta(minutes=2)))
        db.commit()
    asyncio.run(dispatch_all(test_db))
    asyncio.run(dispatch_all(test_db))
    assert sorted(sent) == [("second", "Todo starts now · Report\nDraft"), ("test", "Todo starts now · Report")]
    now += timedelta(minutes=1)
    asyncio.run(dispatch_all(test_db))
    now += timedelta(minutes=1)
    asyncio.run(dispatch_all(test_db))
    asyncio.run(dispatch_all(test_db))
    assert sent[2:] == [("test", "Todo starts now · Report"), ("test", "Todo due · Report")]


def test_credentials_loaded_with_channel(client, test_db):
    headers = {"Authorization": "Bearer " + login(client)["access_token"]}
    data = {"name": "Phone", "provider": "ntfy", "destination": "private", "token": "tk_demo"}
    channel_id = client.post(PATH, headers=headers, json=data).json()["id"]
    with test_db() as db:
        channel = db.get(n.Channel, channel_id)
    # Access after detaching would fail if the token required a second lazy query.
    assert channel.server == n.DEFAULT_SERVER
    assert channel.credential.token == "tk_demo"


def test_bad_hostname(client):
    headers = {"Authorization": "Bearer " + login(client)["access_token"]}
    payload = {"name": "Phone", "provider": "ntfy", "destination": "test", "server": "https://a..com"}
    assert client.post(PATH + "/test", headers=headers, json=payload).status_code == 502


def test_slow_channel_does_not_block_next_scan(client, test_db, monkeypatch):
    now = n.now_utc()
    with test_db() as db:
        for topic in ("slow", "fast"):
            db.add(n.Channel(user_id="admin", name=topic, provider="ntfy", enabled=topic == "slow",
                             address=topic, deadline=False, english=True, show_description=True, since=now))
        db.add(Todo(user_id="admin", title="task", completed=False, scheduled_start_at=now))
        db.commit()

    async def scenario():
        started, cancelled, delivered = asyncio.Event(), asyncio.Event(), asyncio.Event()

        async def publish(token, server, topic, message):
            if topic == "slow":
                started.set()
                try:
                    await asyncio.Event().wait()
                finally:
                    cancelled.set()
            else:
                delivered.set()

        monkeypatch.setitem(n.SENDERS, "ntfy", publish)
        monkeypatch.setattr(n, "SEND_TIMEOUT", 0.5)
        active = {}
        slots = asyncio.Semaphore(2)
        await n.scan(test_db, active, slots)
        await asyncio.wait_for(started.wait(), 2)
        with test_db() as db:
            db.query(n.Channel).filter_by(name="fast").update({"enabled": True})
            db.commit()
        await n.scan(test_db, active, slots)
        await asyncio.wait_for(delivered.wait(), 2)
        assert not cancelled.is_set()
        await asyncio.gather(*active.values())
        assert cancelled.is_set()

    asyncio.run(scenario())
    with test_db() as db:
        assert db.query(n.Delivery).filter_by(retry_at=None).count() == 1
        assert db.query(n.Delivery).count() == 2
