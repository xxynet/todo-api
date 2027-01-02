from datetime import timedelta

import httpx

from app import notifications as n
from app.models import Todo
from tests.test_auth import login

PATH = "/api/v1/users/me/notifications"


def test_preferences(client, monkeypatch):
    sent = []
    monkeypatch.setitem(n.SENDERS, "ntfy", lambda *args: sent.append(args))
    assert client.get(PATH).status_code == 401
    headers = {"Authorization": "Bearer " + login(client)["access_token"]}
    assert not client.get(PATH, headers=headers).json()["channels"]
    data = {"name":"Phone", "provider":"ntfy", "destination":"test_topic"}
    assert client.post(PATH, headers=headers, json={**data, "destination": "../x"}).status_code == 422
    assert client.post(PATH + "/test", headers=headers, json=data).is_success
    assert sent == [(None, "https://ntfy.sh", "test_topic", "测试通知")]
    assert not client.get(PATH, headers=headers).json()["channels"]
    row = client.post(PATH, headers=headers, json=data).json()
    assert client.post(PATH, headers=headers, json=data).status_code == 409
    url = f"{PATH}/{row['id']}"
    assert not client.put(url, headers=headers, json={**data, "enabled": False}).json()["enabled"]
    assert client.delete(url, headers=headers).status_code == 204
    assert not client.get(PATH, headers=headers).json()["channels"]


def test_custom_server(client, monkeypatch):
    server = "https://push.example.org"
    calls = []
    monkeypatch.setattr(n.socket, "getaddrinfo", lambda *a, **kw: [(0,0,0,0,("1.1.1.1",443))])

    def send(self, request, **kwargs):
        calls.append((request.headers["host"], request.headers.get("authorization")))
        assert request.url.host == "1.1.1.1"
        assert request.extensions["sni_hostname"] == request.headers["host"]
        return httpx.Response(200, request=request)

    monkeypatch.setattr(httpx.HTTPTransport, "handle_request", send)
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


def test_dispatch(client, test_db, monkeypatch):
    now = n.now_utc()
    monkeypatch.setattr(n, "now_utc", lambda: now)
    sent = []

    def publish(user_id, server, topic, message):
        sent.append((topic, message))
        if len(sent) == 1:
            raise httpx.ConnectError("offline")

    monkeypatch.setitem(n.SENDERS, "ntfy", publish)
    with test_db() as db:
        db.add(n.Channel(user_id="admin", name="A", provider="ntfy", enabled=True, address="test", deadline=True,
                              english=True, show_title=False, since=now))
        db.add(n.Channel(user_id="admin", name="B", provider="ntfy", enabled=True, address="second",
                         deadline=False, english=True, show_title=False, since=now))
        for done in [True, False]:
            db.add(Todo(user_id="admin", title="private", completed=done,
                        scheduled_start_at=now, scheduled_end_at=now + timedelta(minutes=2)))
        db.commit()
    n.dispatch(test_db)
    n.dispatch(test_db)
    assert sent == [("test", "Todo starts now"), ("second", "Todo starts now")]
    now += timedelta(minutes=1)
    n.dispatch(test_db)
    now += timedelta(minutes=1)
    n.dispatch(test_db)
    n.dispatch(test_db)
    assert sent == [("test", "Todo starts now"), ("second", "Todo starts now"),
                    ("test", "Todo starts now"), ("test", "Todo due")]
