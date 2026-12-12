"""Step 4 tests: tasks CRUD, AI extraction, accept/dismiss, isolation."""
from __future__ import annotations

from sqlalchemy import select

ALICE = "alice_tasks@example.com"
BOB = "bob_tasks@example.com"


def _register(client, email):
    resp = client.post(
        "/api/v1/auth/register",
        json={"name": email.split("@")[0], "email": email, "password": "password123"},
    )
    assert resp.status_code == 201, resp.get_json()


def _login(client, email):
    resp = client.post(
        "/api/v1/auth/login", json={"email": email, "password": "password123"}
    )
    assert resp.status_code == 200, resp.get_json()
    cookies, csrf = [], None
    for c in resp.headers.getlist("Set-Cookie"):
        parts = c.split(";")[0].split("=", 1)
        if len(parts) == 2:
            name, value = parts
            cookies.append(f"{name}={value}")
            if name == "csrf_access_token":
                csrf = value
    headers = {"Cookie": "; ".join(cookies)}
    if csrf:
        headers["X-CSRF-TOKEN"] = csrf
    return headers


def _seed(app, email):
    with app.app_context():
        from app.cli import seed_database

        seed_database(email)


def _first_message_id(client, headers):
    resp = client.get("/api/v1/mail", headers=headers)
    assert resp.status_code == 200, resp.get_json()
    return resp.get_json()["messages"][0]["id"]


def test_manual_task_crud(app, client):
    _register(client, ALICE)
    headers = _login(client, ALICE)

    resp = client.post(
        "/api/v1/tasks",
        json={"title": "Prepare the renewal packet"},
        headers=headers,
    )
    assert resp.status_code == 201, resp.get_json()
    task = resp.get_json()
    assert task["title"] == "Prepare the renewal packet"
    assert task["status"] == "open"

    resp = client.get("/api/v1/tasks", headers=headers)
    assert resp.status_code == 200
    assert [t["id"] for t in resp.get_json()["tasks"]] == [task["id"]]

    resp = client.patch(
        f"/api/v1/tasks/{task['id']}",
        json={"title": "Prepare renewal packet (final)", "due_at": "2027-01-05T17:00:00Z"},
        headers=headers,
    )
    assert resp.status_code == 200, resp.get_json()
    patched = resp.get_json()
    assert patched["title"] == "Prepare renewal packet (final)"
    assert patched["due_at"].startswith("2027-01-05T17:00")

    resp = client.patch(
        f"/api/v1/tasks/{task['id']}", json={"status": "done"}, headers=headers
    )
    assert resp.status_code == 200
    assert resp.get_json()["status"] == "done"

    resp = client.delete(f"/api/v1/tasks/{task['id']}", headers=headers)
    assert resp.status_code == 200

    resp = client.get("/api/v1/tasks", headers=headers)
    assert resp.get_json()["tasks"] == []


def test_task_from_message_uses_provider(app, client):
    _register(client, ALICE)
    _seed(app, ALICE)
    headers = _login(client, ALICE)
    message_id = _first_message_id(client, headers)

    resp = client.post(
        "/api/v1/tasks", json={"from_message": message_id}, headers=headers
    )
    assert resp.status_code == 201, resp.get_json()
    task = resp.get_json()
    assert task["source_message_id"] == message_id
    assert task["title"]
    assert task["confidence"] in (1, 2, 3)
    assert task["status"] in ("suggested", "open")


def test_accept_suggested_task(app, client):
    _register(client, ALICE)
    headers = _login(client, ALICE)

    with app.app_context():
        from app.extensions import db
        from app.models import Task, User

        user = db.session.execute(select(User).filter_by(email=ALICE)).scalar_one()
        task = Task(user_id=user.id, title="Suggested follow-up", status="suggested")
        db.session.add(task)
        db.session.commit()
        task_id = task.id

    resp = client.post(f"/api/v1/tasks/{task_id}/accept", headers=headers)
    assert resp.status_code == 200, resp.get_json()
    assert resp.get_json()["status"] == "open"

    resp = client.post(f"/api/v1/tasks/{task_id}/accept", headers=headers)
    assert resp.status_code == 409


def test_tasks_are_user_scoped(app, client):
    client_b = app.test_client()
    _register(client, ALICE)
    _register(client_b, BOB)
    alice = _login(client, ALICE)
    bob = _login(client_b, BOB)

    resp = client.post(
        "/api/v1/tasks", json={"title": "Alice private task"}, headers=alice
    )
    task_id = resp.get_json()["id"]

    assert client_b.get("/api/v1/tasks", headers=bob).get_json()["tasks"] == []
    for method, path, body in (
        ("patch", f"/api/v1/tasks/{task_id}", {"title": "hijack"}),
        ("post", f"/api/v1/tasks/{task_id}/accept", None),
        ("delete", f"/api/v1/tasks/{task_id}", None),
    ):
        fn = getattr(client_b, method)
        resp = fn(path, json=body, headers=bob) if body else fn(path, headers=bob)
        assert resp.status_code == 404, (method, path, resp.get_json())

    # Alice's task is untouched.
    tasks = client.get("/api/v1/tasks", headers=alice).get_json()["tasks"]
    assert len(tasks) == 1 and tasks[0]["title"] == "Alice private task"


def test_task_requires_auth(client):
    resp = client.get("/api/v1/tasks")
    assert resp.status_code == 401
