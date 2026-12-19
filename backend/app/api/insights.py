"""Insights, activity and digest blueprint."""
from __future__ import annotations

import statistics
from datetime import datetime, timedelta, timezone

from flask import Blueprint, jsonify, request
from flask_jwt_extended import get_jwt_identity, jwt_required

from sqlalchemy import or_

from ..extensions import db
from ..models import ActivityLog, Draft, Label, Message, Reminder, Settings
from ..services.triage import CAT_NAMES
from ..services.digest import build_digest_payload

bp = Blueprint("insights", __name__)


def _err(code: str, message: str, status: int = 400):
    return jsonify({"error": {"code": code, "message": message}}), status


def _active_account_id(user_id: str) -> str | None:
    settings = db.session.get(Settings, user_id)
    return settings.active_account_id if settings else None


def _utc(value: datetime | None) -> datetime | None:
    if value is None:
        return None
    if value.tzinfo is None:
        return value.replace(tzinfo=timezone.utc)
    return value.astimezone(timezone.utc)


def _fmt_minutes(minutes: float | None) -> str:
    if minutes is None:
        return "0m"
    total = max(0, int(round(minutes)))
    hours, mins = divmod(total, 60)
    return f"{hours}h {mins:02d}m" if hours else f"{mins}m"


@bp.get("/activity")
@jwt_required()
def get_activity():
    user_id = get_jwt_identity()
    logs = (
        db.session.query(ActivityLog)
        .filter(ActivityLog.user_id == user_id)
        .order_by(ActivityLog.created_at.desc())
        .limit(200)
        .all()
    )
    return jsonify({"activity": [entry.to_dict() for entry in logs]}), 200


@bp.get("/insights")
@jwt_required()
def get_insights():
    user_id = get_jwt_identity()

    try:
        rng = int(request.args.get("range", 7))
    except (TypeError, ValueError):
        return _err("invalid_range", "Range must be 7 or 30 days.", 400)
    if rng not in (7, 30):
        return _err("invalid_range", "Range must be 7 or 30 days.", 400)

    now = datetime.now(timezone.utc)
    since = now - timedelta(days=rng)

    all_messages = (
        db.session.query(Message).filter(Message.user_id == user_id).all()
    )
    active_account_id = _active_account_id(user_id)
    if active_account_id is not None:
        all_messages = [m for m in all_messages if m.account_id == active_account_id]
    messages = [
        m for m in all_messages if _utc(m.received_at) and _utc(m.received_at) >= since
    ]
    all_drafts = db.session.query(Draft).filter(Draft.user_id == user_id).all()
    if active_account_id is not None:
        all_drafts = [d for d in all_drafts if d.account_id == active_account_id]
    drafts = [
        d for d in all_drafts if _utc(d.created_at) and _utc(d.created_at) >= since
    ]

    sent = [d for d in drafts if d.status == "sent"]
    accepted = [
        d for d in drafts if d.status in ("proposed", "edited", "queued", "sent")
    ]
    draft_acceptance = (
        len([d for d in sent if d.version == 1]) / len(accepted) if accepted else 0.0
    )

    # Triage saves ~1 minute per message; an approved reply saves ~6 minutes.
    saved_minutes = len(messages) * 1 + len(sent) * 6

    messages_by_id = {m.id: m for m in all_messages}
    reply_minutes: list[float] = []
    for draft in drafts:
        message = messages_by_id.get(draft.message_id)
        if message and message.received_at and draft.created_at:
            delta = (_utc(draft.created_at) - _utc(message.received_at)).total_seconds() / 60
            if delta >= 0:
                reply_minutes.append(delta)
    median_reply = statistics.median(reply_minutes) if reply_minutes else None

    series = []
    first_day = (now - timedelta(days=rng - 1)).date()
    for offset in range(rng):
        day = first_day + timedelta(days=offset)
        series.append(
            sum(1 for m in messages if _utc(m.received_at).date() == day)
        )

    if messages or drafts:
        note = (
            f"{len(messages)} messages triaged and {len(sent)} replies sent "
            f"in the last {rng} days."
        )
    else:
        note = "No data yet. Seed the demo inbox to see your numbers."

    return (
        jsonify(
            {
                "range": rng,
                "hours_saved": _fmt_minutes(saved_minutes),
                "median_reply": _fmt_minutes(median_reply),
                "reply_time": _fmt_minutes(median_reply),
                "draft_acceptance": round(draft_acceptance, 2),
                "series": series,
                "daily": series,
                "note": note,
            }
        ),
        200,
    )


@bp.get("/digest")
@jwt_required()
def get_digest():
    user_id = get_jwt_identity()
    return jsonify(build_digest_payload(user_id)), 200


@bp.get("/accuracy")
@jwt_required()
def get_accuracy():
    """Accuracy metrics from user's corrections (Settings -> Train data).

    Compares user's labeled lanes against the AI's original classification
    (source='ai') to compute per-lane precision/recall, urgent recall,
    confident-mail accuracy, and needs_review %.
    """
    user_id = get_jwt_identity()

    try:
        rng = int(request.args.get("range", 30))
    except (TypeError, ValueError):
        rng = 30
    if rng not in (7, 30):
        rng = 30

    now = datetime.now(timezone.utc)
    since = now - timedelta(days=rng)

    # Get user's labels in the time range
    labels = (
        db.session.query(Label, Message)
        .join(Message, Label.message_id == Message.id)
        .filter(Label.user_id == user_id)
        .filter(Label.source == "correct")
        .filter(or_(Label.created_at.is_(None), Label.created_at >= since))
        .all()
    )

    if not labels:
        return (
            jsonify(
                {
                    "total": 0,
                    "accuracy": 0.0,
                    "urgent_recall": 0.0,
                    "confident_accuracy": 0.0,
                    "needs_review_pct": 0.0,
                    "lane_metrics": {
                        "urgent": {"precision": 0.0, "recall": 0.0, "f1": 0.0, "support": 0},
                        "needs_reply": {"precision": 0.0, "recall": 0.0, "f1": 0.0, "support": 0},
                        "fyi": {"precision": 0.0, "recall": 0.0, "f1": 0.0, "support": 0},
                        "newsletter": {"precision": 0.0, "recall": 0.0, "f1": 0.0, "support": 0},
                        "low": {"precision": 0.0, "recall": 0.0, "f1": 0.0, "support": 0},
                    },
                    "confusion": {},
                    "recent_labels": [],
                }
            ),
            200,
        )

    # Build comparison: user's label (gold) vs AI's original category
    results = []
    for label, msg in labels:
        gold = label.lane
        if label.predicted_lane is not None:
            predicted = label.predicted_lane
        else:
            predicted = msg.category if msg.category is not None else 1
        conf = msg.confidence if msg.confidence is not None else 0.0
        needs_review = bool(msg.needs_review)
        results.append(
            {
                "id": label.message_id,
                "gold": gold,
                "predicted": predicted,
                "confidence": conf,
                "needs_review": needs_review,
                "from_name": msg.from_name,
                "from_email": msg.from_email,
                "subject": msg.thread.subject if msg.thread else "",
            }
        )

    total = len(results)
    correct = sum(1 for r in results if r["gold"] == r["predicted"])
    accuracy = correct / total if total > 0 else 0.0

    # Per-lane metrics
    lane_metrics = {}
    for lane in range(5):
        lane_name = CAT_NAMES[lane]
        tp = sum(1 for r in results if r["gold"] == lane and r["predicted"] == lane)
        fp = sum(1 for r in results if r["gold"] != lane and r["predicted"] == lane)
        fn = sum(1 for r in results if r["gold"] == lane and r["predicted"] != lane)
        support = sum(1 for r in results if r["gold"] == lane)
        precision = tp / (tp + fp) if (tp + fp) > 0 else 0.0
        recall = tp / support if support > 0 else 0.0
        lane_metrics[lane_name] = {
            "precision": round(precision, 3),
            "recall": round(recall, 3),
            "f1": round(2 * precision * recall / (precision + recall), 3) if (precision + recall) > 0 else 0.0,
            "support": support,
        }

    urgent_recall = lane_metrics["urgent"]["recall"]

    # Confident-mail accuracy (confidence >= 0.6)
    confident = [r for r in results if r["confidence"] >= 0.6]
    confident_correct = sum(1 for r in confident if r["gold"] == r["predicted"])
    confident_accuracy = confident_correct / len(confident) if confident else 0.0

    # Needs review %
    needs_review_count = sum(1 for r in results if r["needs_review"])
    needs_review_pct = needs_review_count / total if total > 0 else 0.0

    # Confusion matrix
    confusion = {}
    for gold in range(5):
        confusion[CAT_NAMES[gold]] = {}
        for pred in range(5):
            confusion[CAT_NAMES[gold]][CAT_NAMES[pred]] = sum(
                1 for r in results if r["gold"] == gold and r["predicted"] == pred
            )

    # Recent labels (last 10)
    recent = sorted(results, key=lambda r: r["id"], reverse=True)[:10]

    return (
        jsonify(
            {
                "total": total,
                "accuracy": round(accuracy, 3),
                "urgent_recall": round(urgent_recall, 3),
                "confident_accuracy": round(confident_accuracy, 3),
                "needs_review_pct": round(needs_review_pct, 3),
                "lane_metrics": lane_metrics,
                "confusion": confusion,
                "recent_labels": recent,
            }
        ),
        200,
    )


@bp.get("/reminders")
@jwt_required()
def get_reminders():
    """No-reply follow-ups for the current user (in-app only)."""
    user_id = get_jwt_identity()

    rows = (
        db.session.query(Reminder, Message)
        .join(Message, Reminder.message_id == Message.id)
        .filter(Message.user_id == user_id)
    )
    active_account_id = _active_account_id(user_id)
    if active_account_id is not None:
        rows = rows.filter(Message.account_id == active_account_id)
    rows = rows.order_by(Reminder.remind_at.asc()).all()

    reminders = []
    for reminder, message in rows:
        item = reminder.to_dict()
        item.update(
            {
                "from_name": message.from_name,
                "from_email": message.from_email,
                "subject": message.thread.subject if message.thread else "",
                "snippet": message.snippet,
            }
        )
        reminders.append(item)

    return jsonify({"reminders": reminders}), 200
