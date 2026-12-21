import time

import pytest

from app.models import AccessKey

ROOT = "/api/v1"
KEYS = ROOT + "/access-keys"
TODOS = ROOT + "/todos"
HISTORY = ROOT + "/todo-history"
WHO = ROOT + "/auth/whoami"
CATEGORIES = ROOT + "/categories"
ALL = ["todos:" + x for x in ("read", "create", "update", "delete", "complete", "move")] + ["categories:read"]
POLICY = dict(name="Kira", permissions=ALL, allow_uncategorized=True)


def bearer(secret):
    return {"Authorization": f"Bearer {secret}"}


@pytest.fixture
def owner(client):
    result = client.post(ROOT + "/auth/login", json=dict(user_id="admin", password="admin-password-123"))
    return bearer(result.json()["access_token"])


def issue(client, owner, **changes):
    response = client.post(KEYS, headers=owner, json=POLICY | changes)
    assert response.status_code == 201, response.text
    assert response.headers["cache-control"] == "no-store"
    data = response.json()
    return KEYS + "/" + str(data["id"]), bearer(data["secret"])


def create(client, headers, **fields):
    payload = {"title": "Example"} | fields
    if "todo_ak_" not in headers["Authorization"]:
        payload.setdefault("user_id", "admin")
    r = client.post(TODOS, headers=headers, json=payload)
    assert r.status_code == 201, r.text
    return r.json()


def test_lifecycle_and_history(client, owner, test_db):
    path, key = issue(client, owner)
    assert client.get(WHO, headers=key).json()["name"] == "Kira"
    for target in (KEYS, HISTORY, ROOT + "/users/me"):
        assert client.get(target, headers=key).status_code == 401
    assert client.post(CATEGORIES, headers=key, json={"name": "Test"}).status_code == 401
    data = client.get(KEYS, headers=owner).json()[0]
    assert data["last_used_at"] and "secret" not in data and "token_hash" not in data
    with test_db() as db:
        assert db.get(AccessKey, data["id"]).token_hash not in key["Authorization"]
    item = create(client, key)
    target = TODOS + "/" + str(item["id"])
    assert item["created_by"]["name"] == "Kira" and item["can_edit"]
    assert client.post(path + "/pause", headers=owner).is_success
    assert client.get(WHO, headers=key).status_code == 401
    assert client.post(path + "/resume", headers=owner).is_success
    assert client.get(WHO, headers=key).is_success
    rotated = bearer(client.post(path + "/rotate", headers=owner).json()["secret"])
    assert client.get(WHO, headers=key).status_code == 401
    assert client.put(path, headers=owner, json=POLICY | {"name": "New"}).is_success
    assert client.patch(target, headers=rotated, json={"title": "Later"}).is_success
    assert client.post(path + "/revoke", headers=owner).is_success
    assert client.get(WHO, headers=rotated).status_code == 401
    assert client.post(path + "/resume", headers=owner).status_code == 409
    assert client.delete(path, headers=owner).status_code == 204
    data = client.get(target, headers=owner).json()
    assert data["created_by"]["name"] == "Kira" and data["updated_by"]["name"] == "New"
    _, other = issue(client, owner)
    assert client.delete(target, headers=other).status_code == 403
    assert client.delete(target, headers=owner).is_success
    create(client, owner)
    events = client.get(HISTORY, headers=owner, params={"history_id": item["history_id"]}).json()
    assert [e["actor"]["name"] for e in events] == ["Administrator", "New", "Kira"]
    assert events[1]["changes"]["title"] == ["Example", "Later"]


def test_boundaries_and_cascades(client, owner):
    category = client.post(CATEGORIES, headers=owner, json={"name": "Work"}).json()["id"]
    _, key = issue(client, owner, category_ids=[category], allow_uncategorized=False)
    private = create(client, owner)
    assert client.get(TODOS + "/" + str(private["id"]), headers=key).status_code == 404
    assert client.get(TODOS, headers=key).json() == []
    parent = create(client, key, category_id=category)
    url = TODOS + "/" + str(parent["id"])
    assert client.patch(url, headers=key, json={"category_id": None}).status_code == 403
    child = create(client, owner, parent_id=parent["id"])
    second = create(client, key, parent_id=parent["id"])
    for change in (dict(completed=True, complete_subtasks=True), dict(subtask_ids=[second["id"], child["id"]])):
        assert client.patch(url, headers=key, json=change).status_code == 403
    assert client.delete(url, headers=key).status_code == 403
    assert not client.get(url, headers=owner).json()["completed"]
    assert client.delete(CATEGORIES + "/" + str(category), headers=owner).is_success
    client.post(CATEGORIES, headers=owner, json={"name": "Replacement"})
    assert client.get(CATEGORIES, headers=key).json() == []


def test_independent_permissions(client, owner, test_db):
    _, inbox = issue(client, owner, permissions=["todos:create"])
    result = create(client, inbox)
    assert list(result) == ["id"]
    assert client.get(TODOS, headers=inbox).status_code == 403
    assert client.post(TODOS, headers=inbox, json=dict(title="a", completed=True)).status_code == 403
    path, key = issue(client, owner, permissions=["todos:read", "todos:complete"], write_scope="owned")
    url = TODOS + "/" + str(result["id"])
    assert client.patch(url, headers=key, json={"completed": True}).is_success
    for fields in (dict(title="x", completed=False), dict(category_id=None), dict(description="x")):
        assert client.patch(url, headers=key, json=fields).status_code == 403
    assert client.delete(url, headers=key).status_code == 403
    with test_db() as db:
        db.get(AccessKey, int(path.split("/")[-1])).expires_at = int(time.time()) - 1
        db.commit()
    assert client.get(WHO, headers=key).status_code == 401


def test_shared_access_intersects_live_permissions(client, owner):
    credentials = dict(user_id="member", password="member-password")
    assert client.post(ROOT + "/users/register", json={
        "id": "member", "nickname": "Member", "password": credentials["password"],
    }).is_success
    member = bearer(client.post(ROOT + "/auth/login", json=credentials).json()["access_token"])
    category = client.post(CATEGORIES, headers=owner, json={"name": "Shared"}).json()["id"]
    grant = f"{CATEGORIES}/{category}/permissions/member"
    task = create(client, owner, category_id=category)
    url = TODOS + "/" + str(task["id"])
    assert client.put(grant, headers=owner, json={"role": "view"}).is_success
    path, key = issue(client, member, allow_shared=True, write_scope="all", category_ids=[category],
                      permissions=["todos:read", "todos:update"])
    assert client.delete(path, headers=owner).status_code == 404
    assert client.get(CATEGORIES, headers=key).status_code == 403
    assert client.get(url, headers=key).json()["category"] is None
    assert client.patch(url, headers=key, json={"title": "Denied"}).status_code == 403
    assert client.put(grant, headers=owner, json={"role": "edit"}).is_success
    _, restricted = issue(client, member)
    assert client.get(url, headers=restricted).status_code == 404
    assert client.patch(url, headers=key, json={"title": "Updated"}).is_success
    assert client.delete(grant, headers=owner).is_success
    assert client.get(url, headers=key).status_code == 404
    assert client.get(TODOS, headers=key).json() == []
    assert [e["action"] for e in client.get(HISTORY, headers=member).json()] == ["update"]
    assert [e["action"] for e in client.get(HISTORY, headers=owner).json()] == ["update", "create"]
