"""Settings blueprint."""
from __future__ import annotations

import json
from datetime import datetime, timezone

from flask import Blueprint, jsonify, make_response, request
from flask_jwt_extended import jwt_required, get_jwt_identity, unset_jwt_cookies
from sqlalchemy import delete, select

from ..extensions import db
from ..models import (
    Account,
    ActivityLog,
    AiTriageCache,
    CalendarEvent,
    CorrectedMail,
    Draft,
    DraftEdit,
    Feedback,
    Label,
    LearnedRule,
    Message,
    Outbox,
    PendingSend,
    Reminder,
    SenderStats,
    Settings,
    SlotProposal,
    Task,
    Thread,
    User,
    VoiceProfile,
)
from ..schemas.settings import (
    DeleteDataRequest,
    KnowledgeProfile,
    SettingsProfilePatchRequest,
    SettingsResponse,
    SettingsPatchRequest,
)
from ..services.audit import log_action

bp = Blueprint("settings", __name__)


def _err(code: str, message: str, status: int = 400):
    return jsonify({"error": {"code": code, "message": message}}), status


@bp.get("/settings")
@jwt_required()
def get_settings():
    user_id = get_jwt_identity()
    settings = db.session.get(Settings, user_id)
    if not settings:
        return _err("not_found", "Settings not found.", 404)
    user = db.session.get(User, user_id)
    data = SettingsResponse.model_validate(
        settings, from_attributes=True
    ).model_dump()
    data["user_name"] = user.name if user else ""
    data["knowledge_profile"] = settings.knowledge_profile
    return jsonify(data), 200


@bp.patch("/settings")
@jwt_required()
def patch_settings():
    user_id = get_jwt_identity()
    settings = db.session.get(Settings, user_id)
    if not settings:
        return _err("not_found", "Settings not found.", 404)

    try:
        data = SettingsPatchRequest(**request.get_json(force=True) or {})
    except Exception as exc:
        return _err("invalid_request", str(exc) or "Invalid request body.", 400)

    changed = []
    if data.name is not None:
        name = data.name.strip()
        if not name:
            return _err("invalid_name", "Name cannot be empty.", 400)
        user = db.session.get(User, user_id)
        if user is None:
            return _err("not_found", "User not found.", 404)
        user.name = name
        db.session.add(user)
        changed.append("name")

    for field in ("access_level", "learn_style", "track_replies", "retention", "reduce_motion"):
        value = getattr(data, field, None)
        if value is not None:
            setattr(settings, field, value)
            changed.append(field)

    db.session.add(settings)
    db.session.commit()

    log_action(
        user_id,
        "settings_changed",
        f"updated: {', '.join(changed)}",
    )

    user = db.session.get(User, user_id)
    data = SettingsResponse.model_validate(
        settings, from_attributes=True
    ).model_dump()
    data["user_name"] = user.name if user else ""
    return jsonify(data), 200


@bp.patch("/settings/profile")
@jwt_required()
def patch_profile():
    user_id = get_jwt_identity()
    settings = db.session.get(Settings, user_id)
    if not settings:
        return _err("not_found", "Settings not found.", 404)

    try:
        data = SettingsProfilePatchRequest(**request.get_json(force=True) or {})
    except Exception as exc:
        return _err("invalid_request", str(exc) or "Invalid request body.", 400)

    if data.profile is None:
        return _err("invalid_request", "profile is required.", 400)

    profile_dict = data.profile.model_dump(exclude_none=True)
    settings.knowledge_profile = json.dumps(profile_dict)
    db.session.add(settings)
    db.session.commit()

    log_action(
        user_id,
        "profile_changed",
        f"updated: {', '.join(profile_dict.keys())}",
    )

    user = db.session.get(User, user_id)
    data = SettingsResponse.model_validate(
        settings, from_attributes=True
    ).model_dump()
    data["user_name"] = user.name if user else ""
    data["knowledge_profile"] = settings.knowledge_profile
    return jsonify(data), 200


def _export_payload(user_id: str) -> dict:
    user = db.session.get(User, user_id)
    settings = db.session.get(Settings, user_id)
    accounts = (
        db.session.query(Account).filter(Account.user_id == user_id).all()
    )
    account_ids = [a.id for a in accounts]
    threads = (
        db.session.query(Thread)
        .filter(Thread.account_id.in_(account_ids))
        .all()
        if account_ids
        else []
    )
    messages = (
        db.session.query(Message).filter(Message.user_id == user_id).all()
    )
    drafts = db.session.query(Draft).filter(Draft.user_id == user_id).all()
    tasks = db.session.query(Task).filter(Task.user_id == user_id).all()
    activity = (
        db.session.query(ActivityLog)
        .filter(ActivityLog.user_id == user_id)
        .order_by(ActivityLog.created_at.desc())
        .all()
    )

    return {
        "exported_at": datetime.now(timezone.utc).isoformat(),
        "user": user.to_dict() if user else None,
        "settings": settings.to_dict() if settings else None,
        "accounts": [a.to_dict() for a in accounts],
        "threads": [t.to_dict() for t in threads],
        "messages": [m.to_dict() for m in messages],
        "drafts": [d.to_dict() for d in drafts],
        "tasks": [t.to_dict() for t in tasks],
        "activity": [entry.to_dict() for entry in activity],
    }


@bp.route("/settings/export", methods=["GET", "POST"])
@jwt_required()
def export_data():
    user_id = get_jwt_identity()
    user = db.session.get(User, user_id)
    if not user:
        return _err("not_found", "User not found.", 404)

    payload = _export_payload(user_id)
    log_action(user_id, "export", "User data exported", approved_by_user=True)

    response = make_response(json.dumps(payload, indent=2, default=str))
    response.headers["Content-Type"] = "application/json; charset=utf-8"
    response.headers["Content-Disposition"] = 'attachment; filename="inboxpilot-export.json"'
    return response, 200


@bp.delete("/settings/data")
@jwt_required()
def delete_data():
    user_id = get_jwt_identity()
    user = db.session.get(User, user_id)
    if not user:
        return _err("not_found", "User not found.", 404)

    try:
        data = DeleteDataRequest(**request.get_json(force=True) or {})
    except Exception as exc:
        return _err("invalid_request", str(exc) or "Invalid request body.", 400)

    if data.confirm_email.strip().lower() != user.email.lower():
        return _err(
            "confirm_email_mismatch",
            "Type your email exactly to confirm deletion.",
            400,
        )

    log_action(
        user_id,
        "delete_all",
        "Deleted the account and all related data",
        approved_by_user=True,
    )

    message_ids = select(Message.id).where(Message.user_id == user_id)
    draft_ids = select(Draft.id).where(Draft.user_id == user_id)
    account_ids = select(Account.id).where(Account.user_id == user_id)

    # Children first, then the owning rows. SQLite FKs are not guaranteed to be
    # enforced, so the order is explicit.
    db.session.execute(delete(Label).where(Label.user_id == user_id))
    db.session.execute(delete(CorrectedMail).where(CorrectedMail.user_id == user_id))
    db.session.execute(delete(LearnedRule).where(LearnedRule.user_id == user_id))
    db.session.execute(delete(SenderStats).where(SenderStats.user_id == user_id))
    db.session.execute(delete(VoiceProfile).where(VoiceProfile.user_id == user_id))
    db.session.execute(delete(Reminder).where(Reminder.message_id.in_(message_ids)))
    db.session.execute(delete(SlotProposal).where(SlotProposal.message_id.in_(message_ids)))
    db.session.execute(delete(DraftEdit).where(DraftEdit.draft_id.in_(draft_ids)))
    db.session.execute(delete(PendingSend).where(PendingSend.draft_id.in_(draft_ids)))
    db.session.execute(delete(Outbox).where(Outbox.draft_id.in_(draft_ids)))
    db.session.execute(delete(AiTriageCache).where(AiTriageCache.message_id.in_(message_ids)))
    db.session.execute(delete(Draft).where(Draft.user_id == user_id))
    db.session.execute(delete(Task).where(Task.user_id == user_id))
    db.session.execute(delete(Feedback).where(Feedback.user_id == user_id))
    db.session.execute(delete(ActivityLog).where(ActivityLog.user_id == user_id))
    db.session.execute(delete(Message).where(Message.user_id == user_id))
    db.session.execute(delete(Thread).where(Thread.account_id.in_(account_ids)))
    db.session.execute(delete(CalendarEvent).where(CalendarEvent.account_id.in_(account_ids)))
    db.session.execute(delete(Account).where(Account.user_id == user_id))
    db.session.execute(delete(Settings).where(Settings.user_id == user_id))
    db.session.execute(delete(User).where(User.id == user_id))
    db.session.commit()

    resp = make_response(jsonify({"message": "Everything was removed."}))
    unset_jwt_cookies(resp)
    resp.delete_cookie("ip_session", path="/")
    return resp, 200
