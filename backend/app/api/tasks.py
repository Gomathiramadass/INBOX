"""Tasks blueprint — manual tasks, AI-extracted suggestions, accept, dismiss."""
from __future__ import annotations

from datetime import datetime, timezone

from flask import Blueprint, jsonify, request
from flask_jwt_extended import get_jwt_identity, jwt_required

from ..extensions import db
from ..models import Message, Settings, Task
from ..schemas.tasks import TaskCreateRequest, TaskPatchRequest, TaskResponse
from ..services.ai import get_provider
from ..services.audit import log_action
from ._scope import active_account_criterion

bp = Blueprint("tasks", __name__)


def _err(code: str, message: str, status: int = 400):
    return jsonify({"error": {"code": code, "message": message}}), status


def _get_task(user_id: str, task_id: str) -> Task | None:
    q = (
        db.session.query(Task)
        .filter(Task.id == task_id, Task.user_id == user_id)
    )
    criterion = active_account_criterion(Task, user_id)
    if criterion is not None:
        q = q.filter(criterion)
    return q.first()


def _get_message(user_id: str, message_id: str) -> Message | None:
    q = (
        db.session.query(Message)
        .filter(Message.id == message_id, Message.user_id == user_id)
    )
    criterion = active_account_criterion(Message, user_id)
    if criterion is not None:
        q = q.filter(criterion)
    return q.first()


def _task_json(task: Task) -> dict:
    return TaskResponse.model_validate(task, from_attributes=True).model_dump(mode="json")


def _parse_due(value: str | None) -> datetime | None:
    if not value:
        return None
    parsed = datetime.fromisoformat(value)
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=timezone.utc)
    return parsed


@bp.get("/tasks")
@jwt_required()
def list_tasks():
    user_id = get_jwt_identity()
    q = (
        db.session.query(Task)
        .filter(Task.user_id == user_id, Task.status != "dismissed")
    )
    criterion = active_account_criterion(Task, user_id)
    if criterion is not None:
        q = q.filter(criterion)
    tasks = q.order_by(Task.created_at.desc()).all()
    return jsonify({"tasks": [_task_json(t) for t in tasks]}), 200


@bp.post("/tasks")
@jwt_required()
def create_task():
    user_id = get_jwt_identity()

    try:
        data = TaskCreateRequest(**request.get_json(force=True) or {})
    except Exception as exc:
        return _err("invalid_request", str(exc) or "Invalid request body.", 400)

    try:
        due_at = _parse_due(data.due_at)
    except ValueError:
        return _err("invalid_due_at", "Enter a valid date and time.", 400)

    message = None
    if data.from_message:
        message = _get_message(user_id, data.from_message)
        if not message:
            return _err("not_found", "Message not found.", 404)

    if not data.title and not message:
        return _err("title_required", "Enter a task title.", 400)

    confidence = None
    status = "open"
    title = data.title

    settings = db.session.get(Settings, user_id)
    active_account_id = settings.active_account_id if settings else None

    if message and not title:
        subject = message.thread.subject if message.thread else ""
        extracted = get_provider().extract_tasks(
            {
                "subject": subject,
                "from_name": message.from_name,
                "from_email": message.from_email,
                "snippet": message.snippet,
            }
        )
        if extracted:
            best = extracted[0]
            score = float(best.get("confidence", 0.0))
            title = str(best.get("title") or f"Follow up: {subject}")[:500]
            confidence = max(1, min(3, round(score * 3)))
            # Spec: low-confidence extracted tasks start as suggested.
            status = "suggested" if score < 0.5 else "open"
        else:
            title = f"Follow up: {subject or 'this email'}"[:500]
            confidence = 2
            status = "suggested"

    task = Task(
        user_id=user_id,
        account_id=message.account_id if message else active_account_id,
        source_message_id=message.id if message else None,
        title=title,
        due_at=due_at,
        confidence=confidence,
        status=status,
    )
    db.session.add(task)
    db.session.commit()

    log_action(
        user_id,
        "task_created",
        f"task {task.id}: {task.title}",
        approved_by_user=True,
    )

    return jsonify(_task_json(task)), 201


@bp.patch("/tasks/<string:task_id>")
@jwt_required()
def patch_task(task_id: str):
    user_id = get_jwt_identity()
    task = _get_task(user_id, task_id)
    if not task:
        return _err("not_found", "Task not found.", 404)

    try:
        data = TaskPatchRequest(**request.get_json(force=True) or {})
    except Exception as exc:
        return _err("invalid_request", str(exc) or "Invalid request body.", 400)

    changed = []

    if data.title is not None:
        title = data.title.strip()
        if not title:
            return _err("invalid_request", "Task title cannot be empty.", 400)
        task.title = title
        changed.append("title")

    if "due_at" in data.model_fields_set:
        try:
            task.due_at = _parse_due(data.due_at)
        except ValueError:
            return _err("invalid_due_at", "Enter a valid date and time.", 400)
        changed.append("due_at")

    if data.status is not None:
        task.status = data.status
        changed.append("status")

    db.session.add(task)
    db.session.commit()

    log_action(user_id, "task_updated", f"task {task.id}: {', '.join(changed) or 'no changes'}")

    return jsonify(_task_json(task)), 200


@bp.post("/tasks/<string:task_id>/accept")
@jwt_required()
def accept_task(task_id: str):
    user_id = get_jwt_identity()
    task = _get_task(user_id, task_id)
    if not task:
        return _err("not_found", "Task not found.", 404)

    if task.status != "suggested":
        return _err("invalid_state", "Only suggested tasks can be accepted.", 409)

    task.status = "open"
    db.session.add(task)
    db.session.commit()

    log_action(user_id, "task_accepted", f"task {task.id}: {task.title}", approved_by_user=True)

    return jsonify(_task_json(task)), 200


@bp.delete("/tasks/<string:task_id>")
@jwt_required()
def dismiss_task(task_id: str):
    user_id = get_jwt_identity()
    task = _get_task(user_id, task_id)
    if not task:
        return _err("not_found", "Task not found.", 404)

    task.status = "dismissed"
    db.session.add(task)
    db.session.commit()

    log_action(user_id, "task_dismissed", f"task {task.id}: {task.title}", approved_by_user=True)

    return jsonify({"message": "Task dismissed."}), 200
