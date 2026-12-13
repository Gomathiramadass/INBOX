"""Prompt 5 accuracy layers: training labels, learned rules, sender stats."""
from __future__ import annotations

import uuid

import pytest

ALICE = "alice_prompt5@example.com"


def _register(client, email=ALICE):
    resp = client.post(
        "/api/v1/auth/register",
        json={"name": "Kothaa", "email": email, "password": "password123"},
    )
    assert resp.status_code == 201, resp.get_json()


def _login(client, email=ALICE):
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


def _seed(app, email=ALICE):
    with app.app_context():
        from app.cli import seed_database

        seed_database(email)


def _messages(client, headers):
    resp = client.get("/api/v1/mail", headers=headers)
    assert resp.status_code == 200, resp.get_json()
    return resp.get_json()["messages"]


def _user_id(email=ALICE):
    from app.models import User

    return User.query.filter_by(email=email).first().id


def test_label_stores_the_original_prediction(app, client):
    _register(client)
    _seed(app)
    headers = _login(client)
    message = next(m for m in _messages(client, headers) if m["from_name"] == "Maya Ortiz")
    original = message["category"]
    target = 3 if original != 3 else 2

    resp = client.post(
        "/api/v1/labels",
        json={"message_id": message["id"], "lane": target},
        headers=headers,
    )
    assert resp.status_code == 200, resp.get_json()

    labels = client.get("/api/v1/labels", headers=headers).get_json()["labels"]
    row = next(l for l in labels if l["message_id"] == message["id"])
    assert row["lane"] == target
    assert row["predicted_lane"] == original


def test_accuracy_uses_the_saved_prediction(app, client):
    _register(client)
    _seed(app)
    headers = _login(client)
    message = next(m for m in _messages(client, headers) if m["from_name"] == "Maya Ortiz")
    original = message["category"]
    target = 3 if original != 3 else 2

    client.post(
        "/api/v1/labels",
        json={"message_id": message["id"], "lane": target},
        headers=headers,
    )

    data = client.get("/api/v1/accuracy", headers=headers).get_json()
    assert data["total"] == 1
    assert data["accuracy"] == 0.0
    assert data["lane_metrics"]["newsletter"]["support"] in (0, 1)
    recent = data["recent_labels"][0]
    assert recent["gold"] == target
    assert recent["predicted"] == original


def test_train_endpoint_moves_on_and_honours_skip(app, client):
    _register(client)
    _seed(app)
    headers = _login(client)

    first = client.get("/api/v1/labels/train", headers=headers).get_json()["message"]
    assert first
    client.post(
        "/api/v1/labels",
        json={"message_id": first["id"], "lane": 1},
        headers=headers,
    )

    second = client.get("/api/v1/labels/train", headers=headers).get_json()["message"]
    assert second and second["id"] != first["id"]

    skipped = client.get(
        f"/api/v1/labels/train?skip={second['id']}", headers=headers
    ).get_json()["message"]
    assert skipped and skipped["id"] not in (first["id"], second["id"])


def test_learned_rule_confirms_after_two_corrections(app, client):
    _register(client)
    _seed(app)
    headers = _login(client)
    message = next(m for m in _messages(client, headers) if m["from_name"] == "Maya Ortiz")

    with app.app_context():
        from app.extensions import db
        from app.models import Message
        from app.services.learned_rules import get_learned_rule, record_correction

        uid = _user_id()
        first = db.session.get(Message, message["id"])
        second = Message(
            id=str(uuid.uuid4()),
            thread_id=first.thread_id,
            user_id=uid,
            from_name=first.from_name,
            from_email=first.from_email,
            snippet="Second report",
            category=1,
        )
        db.session.add(second)
        db.session.commit()

        subject = first.thread.subject
        record_correction(uid, first.id, 3, first.from_email, subject)
        db.session.commit()
        assert get_learned_rule(uid, first.from_email, subject) is None

        record_correction(uid, second.id, 3, second.from_email, subject)
        db.session.commit()
        rule = get_learned_rule(uid, first.from_email, subject)
        assert rule is not None
        assert rule.lane == 3
        assert rule.confirmed is True


def test_sender_stats_track_replies(app, client):
    _register(client)
    _seed(app)
    headers = _login(client)
    message = next(m for m in _messages(client, headers) if m["from_name"] == "Maya Ortiz")

    with app.app_context():
        from app.extensions import db
        from app.services.sender_stats import get_sender_stats, update_sender_stats

        uid = _user_id()
        before = get_sender_stats(uid, message["from_email"])
        before_received = before.messages_received if before else 0
        before_replied = before.times_replied if before else 0

        stats = update_sender_stats(uid, message["from_email"], received=True, replied=True)
        db.session.commit()
        assert stats.messages_received == before_received + 1
        assert stats.times_replied == before_replied + 1
        assert stats.sender_importance > 0

        fetched = get_sender_stats(uid, message["from_email"])
        assert fetched is not None
        assert fetched.sender_email == message["from_email"].lower()


def test_reclassify_records_the_old_lane(app, client):
    _register(client)
    _seed(app)
    headers = _login(client)
    message = next(m for m in _messages(client, headers) if m["from_name"] == "Maya Ortiz")
    old = message["category"]
    new = 4 if old != 4 else 0

    resp = client.post(
        f"/api/v1/mail/{message['id']}/reclassify",
        json={"category": new},
        headers=headers,
    )
    assert resp.status_code == 200, resp.get_json()

    labels = client.get("/api/v1/labels", headers=headers).get_json()["labels"]
    row = next(l for l in labels if l["message_id"] == message["id"])
    assert row["lane"] == new
    assert row["predicted_lane"] == old
