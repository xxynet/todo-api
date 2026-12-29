from fastapi.testclient import TestClient

from tests.conftest import TEST_ADMIN_PASSWORD


PASSWORD = "safe-password-123"


def credentials(client: TestClient, user_id: str, password: str = PASSWORD) -> dict[str, str]:
    response = client.post("/api/v1/auth/login", json={"user_id": user_id, "password": password})
    assert response.status_code == 200
    return {"Authorization": f"Bearer {response.json()['access_token']}"}


def admin_credentials(client: TestClient) -> dict[str, str]:
    return credentials(client, "admin", TEST_ADMIN_PASSWORD)


def register_user(client: TestClient, user_id: str = "caleb", nickname: str = "Caleb") -> dict:
    response = client.post(
        "/api/v1/users/register",
        json={"id": user_id, "nickname": nickname, "password": PASSWORD},
    )
    assert response.status_code == 201
    return response.json()


def create_category(client: TestClient, name: str = "Work") -> dict:
    response = client.post("/api/v1/categories", headers=admin_credentials(client), json={"name": name})
    assert response.status_code == 201
    return response.json()


def set_category_permission(client: TestClient, category_id: int, user_id: str, role: str) -> dict:
    response = client.put(
        f"/api/v1/categories/{category_id}/permissions/{user_id}",
        headers=admin_credentials(client),
        json={"role": role},
    )
    assert response.status_code == 200
    return response.json()


def test_health(client: TestClient) -> None:
    assert client.get("/api/v1/health").json() == {"status": "ok"}


def test_subtask_lifecycle(client: TestClient) -> None:
    url = "/api/v1/todos"
    headers = admin_credentials(client)

    def create(title, **fields):
        response = client.post(url, headers=headers, json=dict(user_id="admin", title=title, **fields))
        assert response.status_code == 201, response.text
        return response.json()

    older = create("Other")
    parent = create("Release", completed=True)
    root = f"{url}/{parent['id']}"
    a = create("Build", parent_id=parent["id"], tags=["test"], scheduled_start_at="2026-10-10T12:00:00Z")
    b = create("Deploy", parent_id=parent["id"])
    child = f"{url}/{a['id']}"
    assert client.post(url, headers=headers, json=dict(user_id="admin", title="Nested", parent_id=a["id"])).status_code == 422
    first, = client.get(url, headers=headers, params={"limit": 1}).json()
    assert not first["completed"] and first["can_edit"]
    assert [s["id"] for s in first["subtasks"]] == [a["id"], b["id"]]
    assert first["subtasks"][0]["tags"] == ["test"]
    assert client.get(url, headers=headers, params={"offset": 1}).json() == [older]
    assert client.patch(child, headers=headers, json={"description": "Run tests"}).status_code == 200
    for ids in [[a["id"]], [b["id"], b["id"]], [a["id"], older["id"]]]:
        assert client.patch(root, headers=headers, json={"subtask_ids": ids}).status_code == 409
    ids = [b["id"], a["id"]]
    ordered = client.patch(root, headers=headers, json={"subtask_ids": ids}).json()
    assert [s["id"] for s in ordered["subtasks"]] == ids
    assert ordered["subtasks"][1]["description"] == "Run tests"
    assert client.patch(root, headers=headers, json={"completed": True}).status_code == 409
    done = client.patch(root, headers=headers, json={"completed": True, "complete_subtasks": True}).json()
    assert done["completed"] and all(s["completed"] for s in done["subtasks"])
    for completed in [False, True]:
        assert client.patch(child, headers=headers, json={"completed": completed}).status_code == 200
        assert not client.get(root, headers=headers).json()["completed"]
    assert client.patch(root, headers=headers, json={"completed": True}).status_code == 200
    assert client.delete(child, headers=headers).status_code == 204
    assert len(client.get(root, headers=headers).json()["subtasks"]) == 1
    assert client.delete(root, headers=headers).status_code == 204
    assert client.get(f"{url}/{b['id']}", headers=headers).status_code == 404


def test_subtasks_follow_parent_access(client: TestClient) -> None:
    url = "/api/v1/todos"
    admin = admin_credentials(client)
    register_user(client)
    other = credentials(client, "caleb")
    category = create_category(client)["id"]
    parent = client.post(url, headers=admin, json=dict(user_id="admin", title="Plan", category_id=category)).json()
    root = f"{url}/{parent['id']}"
    payload = dict(user_id="caleb", title="Step", parent_id=parent["id"])
    assert client.post(url, headers=other, json=payload).status_code == 404
    set_category_permission(client, category, "caleb", "view")
    assert not client.get(url, headers=other).json()[0]["can_edit"]
    assert client.post(url, headers=other, json=payload).status_code == 403
    set_category_permission(client, category, "caleb", "edit")
    sub = client.post(url, headers=other, json=payload).json()
    assert sub["user_id"] == "admin" and sub["category_id"] == category
    child = f"{url}/{sub['id']}"
    assert client.patch(child, headers=other, json={"category_id": None}).status_code == 422
    set_category_permission(client, category, "caleb", "view")
    assert client.patch(child, headers=other, json={"completed": True}).status_code == 403
    assert client.delete(child, headers=other).status_code == 403
    assert client.get(root, headers=other).json()["subtasks"][0]["id"] == sub["id"]
    assert client.patch(root, headers=admin, json={"category_id": None}).status_code == 200
    assert client.get(child, headers=admin).json()["category_id"] is None
    assert client.get(child, headers=other).status_code == 404
    assert client.get(url, headers=other).json() == []


def test_migrate_existing_todos(tmp_path) -> None:
    from app.database import build_engine, initialize_database

    engine = build_engine(f"sqlite:///{(tmp_path / 'old.db').as_posix()}")
    with engine.begin() as conn:
        conn.exec_driver_sql("CREATE TABLE todos (id INTEGER PRIMARY KEY, title TEXT)")
        conn.exec_driver_sql("INSERT INTO todos VALUES (1, 'existing')")
    initialize_database(engine)
    initialize_database(engine)
    with engine.begin() as conn:
        assert conn.exec_driver_sql("SELECT title, parent_id, sort_order FROM todos").one() == ("existing", None, 0)
        conn.exec_driver_sql("INSERT INTO todos (id, parent_id) VALUES (2, 1)")
        conn.exec_driver_sql("DELETE FROM todos WHERE id = 1")
        assert conn.exec_driver_sql("SELECT COUNT(*) FROM todos").scalar() == 0
    engine.dispose()


def test_user_registration_and_roles(client: TestClient) -> None:
    admin_response = client.get("/api/v1/users/me", headers=admin_credentials(client))
    assert admin_response.status_code == 200
    assert admin_response.json()["role"] == "admin"

    user = register_user(client)
    assert user["role"] == "user"
    assert "password" not in user
    assert client.get("/api/v1/users/me", headers=credentials(client, "caleb")).json()["id"] == "caleb"
    assert client.post(
        "/api/v1/auth/login", json={"user_id": "caleb", "password": "incorrect-password"}
    ).status_code == 401
    assert client.post(
        "/api/v1/users/register", json={"id": "caleb", "nickname": "Another", "password": PASSWORD}
    ).status_code == 409


def test_registration_can_be_disabled(client: TestClient, monkeypatch) -> None:
    from app.config import get_settings

    monkeypatch.setenv("ALLOW_REGISTRATION", "false")
    get_settings.cache_clear()
    assert client.post(
        "/api/v1/users/register", json={"id": "blocked", "nickname": "Blocked", "password": PASSWORD}
    ).status_code == 403
    monkeypatch.undo()
    get_settings.cache_clear()


def test_category_admin_management_and_permissions(client: TestClient) -> None:
    user = register_user(client)
    category = create_category(client)

    assert client.get("/api/v1/categories").status_code == 401
    assert client.post("/api/v1/categories", headers=credentials(client, user["id"]), json={"name": "Blocked"}).status_code == 403
    assert client.get("/api/v1/categories", headers=credentials(client, user["id"])).json() == []

    permission = set_category_permission(client, category["id"], user["id"], "view")
    assert permission == {"category_id": category["id"], "user_id": "caleb", "role": "view", "created_at": permission["created_at"]}
    assert client.get("/api/v1/categories", headers=credentials(client, user["id"])).json()[0]["id"] == category["id"]
    assert client.get(f"/api/v1/categories/{category['id']}", headers=credentials(client, user["id"])).status_code == 200
    assert client.get(f"/api/v1/categories/{category['id']}/permissions", headers=credentials(client, user["id"])).status_code == 403

    updated_permission = set_category_permission(client, category["id"], user["id"], "edit")
    assert updated_permission["role"] == "edit"
    listed_permissions = client.get(
        f"/api/v1/categories/{category['id']}/permissions", headers=admin_credentials(client)
    ).json()
    assert [(item["user_id"], item["role"]) for item in listed_permissions] == [("caleb", "edit")]
    assert client.put(
        f"/api/v1/categories/{category['id']}/permissions/missing", headers=admin_credentials(client), json={"role": "view"}
    ).status_code == 404
    assert client.put(
        f"/api/v1/categories/{category['id']}/permissions/{user['id']}", headers=admin_credentials(client), json={"role": "owner"}
    ).status_code == 422


def test_todo_collaboration_permissions(client: TestClient) -> None:
    editor = register_user(client, "caleb", "Caleb")
    viewer = register_user(client, "bob", "Bob")
    outsider = register_user(client, "eve", "Eve")
    category = create_category(client, "Learning")
    set_category_permission(client, category["id"], editor["id"], "edit")
    set_category_permission(client, category["id"], viewer["id"], "view")

    assert client.get("/api/v1/todos").status_code == 401
    assert client.post(
        "/api/v1/todos",
        headers=credentials(client, viewer["id"]),
        json={"user_id": viewer["id"], "category_id": category["id"], "title": "Viewer cannot create"},
    ).status_code == 403

    create_response = client.post(
        "/api/v1/todos",
        headers=credentials(client, editor["id"]),
        json={
            "user_id": editor["id"],
            "title": "Learn FastAPI",
            "description": "Build a TODO API",
            "category_id": category["id"],
            "tags": ["fastapi", " backend ", "FastAPI"],
            "scheduled_start_at": "2026-09-08T09:00:00Z",
            "scheduled_end_at": "2026-09-08T10:30:00Z",
        },
    )
    assert create_response.status_code == 201
    todo = create_response.json()
    assert todo["tags"] == ["backend", "fastapi"]

    assert client.get(f"/api/v1/todos/{todo['id']}", headers=credentials(client, viewer["id"])).status_code == 200
    assert client.get("/api/v1/todos", headers=credentials(client, viewer["id"])).json()[0]["id"] == todo["id"]
    assert client.patch(
        f"/api/v1/todos/{todo['id']}", headers=credentials(client, viewer["id"]), json={"completed": True}
    ).status_code == 403
    assert client.delete(f"/api/v1/todos/{todo['id']}", headers=credentials(client, viewer["id"])).status_code == 403

    update_response = client.patch(
        f"/api/v1/todos/{todo['id']}", headers=credentials(client, editor["id"]), json={"completed": True, "tags": ["api"]}
    )
    assert update_response.status_code == 200
    assert update_response.json()["completed"] is True
    assert client.get(f"/api/v1/todos/{todo['id']}", headers=credentials(client, outsider["id"])).status_code == 404

    personal_todo = client.post(
        "/api/v1/todos",
        headers=credentials(client, editor["id"]),
        json={"user_id": editor["id"], "title": "Private"},
    ).json()
    assert client.get(f"/api/v1/todos/{personal_todo['id']}", headers=credentials(client, viewer["id"])).status_code == 404

    assert client.delete(
        f"/api/v1/categories/{category['id']}/permissions/{viewer['id']}", headers=admin_credentials(client)
    ).status_code == 204
    assert client.get(f"/api/v1/todos/{todo['id']}", headers=credentials(client, viewer["id"])).status_code == 404


def test_switch_schedule_modes(client: TestClient) -> None:
    user = register_user(client)
    headers = credentials(client, user["id"])
    point = client.post(
        "/api/v1/todos", headers=headers,
        json={"user_id": user["id"], "title": "Night shift", "scheduled_start_at": "2026-09-08T23:30:15Z"},
    ).json()
    assert point["scheduled_end_at"] is None
    url = f"/api/v1/todos/{point['id']}"
    end = {"scheduled_end_at": "2026-09-09T01:00:00Z"}
    period = client.patch(url, headers=headers, json=end).json()
    assert period["scheduled_start_at"] == point["scheduled_start_at"]
    assert period["scheduled_end_at"].startswith("2026-09-09T01:00:00")
    invalid = {"scheduled_start_at": "2026-09-09T02:00:00Z"}
    assert client.patch(url, headers=headers, json=invalid).status_code == 422

    def next_day_ids():
        response = client.get("/api/v1/todos", headers=headers, params={"range_from": "2026-09-09T00:00:00Z"})
        return [item["id"] for item in response.json()]

    assert next_day_ids() == [point["id"]]
    restored = client.patch(url, headers=headers, json={"scheduled_end_at": None}).json()
    assert restored["scheduled_start_at"] == point["scheduled_start_at"]
    assert restored["scheduled_end_at"] is None
    assert next_day_ids() == []
    cleared = client.patch(url, headers=headers, json={"scheduled_start_at": None}).json()
    assert cleared["scheduled_start_at"] is cleared["scheduled_end_at"] is None


def test_time_and_invalid_values(client: TestClient) -> None:
    user = register_user(client)
    time_point = client.post(
        "/api/v1/todos",
        headers=credentials(client, user["id"]),
        json={"user_id": user["id"], "title": "Stand-up", "scheduled_start_at": "2026-09-08T09:00:00Z"},
    )
    assert time_point.status_code == 201
    assert client.post(
        "/api/v1/todos",
        headers=credentials(client, user["id"]),
        json={"user_id": user["id"], "title": "Invalid", "scheduled_end_at": "2026-09-08T10:00:00Z"},
    ).status_code == 422
    assert client.post(
        "/api/v1/todos", headers=credentials(client, user["id"]), json={"title": "Missing user"}
    ).status_code == 422
    assert client.post(
        "/api/v1/todos", headers=credentials(client, user["id"]), json={"user_id": user["id"], "title": "Bad tag", "tags": [" "]}
    ).status_code == 422


def image_url(format_name, size=(3, 3), *, animated=False):
    import base64
    from io import BytesIO

    from PIL import Image

    output = BytesIO()
    options = {}
    if animated:
        options = {"save_all": True, "append_images": [Image.new("RGB", size, "blue")]}
    Image.new("RGB", size, "red").save(output, format_name, **options)
    return f"data:image/{format_name.lower()};base64," + base64.b64encode(output.getvalue()).decode()


def test_todo_images(client: TestClient, test_db, tmp_path, monkeypatch):
    import base64

    from datetime import datetime

    from app import todo_images
    from app.models import Todo, TodoImage

    directory = tmp_path / "data" / "images"
    monkeypatch.setattr(todo_images, "IMAGE_DIR", directory)
    admin = admin_credentials(client)
    register_user(client)
    other = credentials(client, "caleb")
    png = image_url("PNG")
    bad_checksum = (
        "data:image/png;base64,iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0l"
        "EQVR42mP8/x8AAwMCAO+jRZkAAAAASUVORK5CYII="
    )
    path = "/api/v1/todos"
    payload = {"user_id": "admin", "title": "Photo", "description": "**bold**"}
    for invalid in [
        ["data:image/svg+xml;base64,AAAA"], ["data:image/png;base64,AAAA"], [png] * 5,
        ["data:image/png;base64,iVBORw0KGgo="], [bad_checksum], [png[:-4]],
        [image_url("JPEG")[:-8]], [image_url("WEBP")[:-8]],
        [png, image_url("PNG", (4001, 4000))],
    ]:
        assert client.post(path, headers=admin, json={**payload, "images": invalid}).status_code == 422

    assert not list(directory.glob("*"))
    response = client.post(path, headers=admin, json={**payload, "images": [png]})
    assert response.status_code == 201
    todo = response.json()
    assert todo["description"] == "**bold**" and png not in response.text
    image_id, = todo["image_ids"]
    task = f"{path}/{todo['id']}"
    image = f"{task}/images/{image_id}"
    assert client.get(image, headers=other).status_code == 404
    raw = base64.b64decode(png.split(",")[1])
    with test_db() as db:
        row = db.get(TodoImage, image_id)
        assert row.media_type == "image/png" and row.size_bytes == len(raw)
        file = directory / row.filename
        assert file.suffix == ".png" and file.read_bytes() == raw
    download = client.get(image, headers=admin)
    assert download.headers["content-type"] == "image/png" and download.content == raw

    batch = {"items": [
        {"action": "update", "id": todo["id"], "data": {"images": [png]}},
        {"action": "update", "id": 999999, "data": {"title": "missing"}},
    ]}
    assert client.post(f"{path}/batch", headers=admin, json=batch).status_code == 404
    assert list(directory.iterdir()) == [file]
    assert client.get(image, headers=admin).content == raw
    assert client.patch(task, headers=admin, json={"title": "New"}).json()["image_ids"] == [image_id]
    assert client.patch(task, headers=admin, json={"images": [image_id + 1]}).status_code == 422
    # Backdate each edit so the assertions don't depend on database clock precision.
    def backdate_task():
        with test_db() as db:
            db.get(Todo, todo["id"]).updated_at = datetime(2000, 1, 1)
            db.commit()
        return client.get(task, headers=admin).json()["updated_at"]

    before = backdate_task()
    unchanged = client.patch(task, headers=admin, json={"images": [image_id]}).json()
    assert unchanged["updated_at"] == before
    updated = client.patch(task, headers=admin, json={"images": [image_id, png]}).json()
    assert updated["updated_at"] > before
    assert len(updated["image_ids"]) == 2 and updated["image_ids"][0] == image_id
    before = backdate_task()
    cleared = client.patch(task, headers=admin, json={"images": []}).json()
    assert cleared["image_ids"] == []
    assert cleared["updated_at"] > before
    assert client.get(image, headers=admin).status_code == 404
    assert not list(directory.iterdir())

    child = {**payload, "parent_id": todo["id"], "images": [png]}
    assert client.post(path, headers=admin, json=child).status_code == 201
    assert client.patch(task, headers=admin, json={"images": [png]}).status_code == 200
    assert len(list(directory.iterdir())) == 2
    assert client.delete(task, headers=admin).status_code == 204
    assert not list(directory.iterdir())


def test_image_frame_budget(client: TestClient, tmp_path, monkeypatch):
    from app import todo_images

    directory = tmp_path / "images"
    monkeypatch.setattr(todo_images, "IMAGE_DIR", directory)
    monkeypatch.setattr(todo_images, "MAX_IMAGE_PIXELS", 18)
    headers = admin_credentials(client)
    payload = {
        "user_id": "admin", "title": "Images",
        "images": [image_url("JPEG"), image_url("WEBP", animated=True), image_url("PNG", animated=True)],
    }
    response = client.post("/api/v1/todos", headers=headers, json=payload)
    assert response.status_code == 201
    todo = response.json()
    path = f"/api/v1/todos/{todo['id']}"
    files = set(directory.iterdir())
    assert len(files) == 3
    for fmt in ("PNG", "WEBP"):
        # Each 4x3 frame fits on its own, but two frames exceed the budget.
        change = {"images": [image_url(fmt, (4, 3), animated=True)]}
        assert client.patch(path, headers=headers, json=change).status_code == 422
    assert set(directory.iterdir()) == files
    assert client.get(path, headers=headers).json()["image_ids"] == todo["image_ids"]
