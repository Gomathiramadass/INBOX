"""Learned rules from user corrections.

When the user reclassifies a mail, we store (sender or domain, subject_pattern)
-> lane. After 2 consistent corrections for the same key, the rule is confirmed
and applied before AI in triage.
"""
from __future__ import annotations

from app.extensions import db
from app.models import LearnedRule, Label, CorrectedMail


def _key_parts(from_email: str | None, subject_pattern: str | None):
    """Return (target_type, target_value, subject_pattern) for a rule key."""
    domain = ""
    if from_email and "@" in from_email:
        domain = from_email.split("@")[-1].lower()
    email = from_email.lower() if from_email else ""
    return email, domain, subject_pattern


def record_correction(
    user_id: str,
    message_id: str,
    lane: int,
    from_email: str | None = None,
    subject: str | None = None,
    predicted_lane: int | None = None,
) -> None:
    """Record a user correction. After 2 consistent corrections, confirm a
    learned rule and add to corrected_mail for few-shot similarity."""
    from app.extensions import db as _db
    from app.models import Message as _Message

    email, domain, subject_pattern = _key_parts(from_email, subject)

    # Record or update the label (one label row per message_id).
    existing_label = _db.session.query(Label).filter_by(message_id=message_id).first()
    if existing_label is not None:
        existing_label.lane = lane
        if existing_label.predicted_lane is None and predicted_lane is not None:
            existing_label.predicted_lane = predicted_lane
        existing_label.source = "correct"
        _db.session.add(existing_label)
    else:
        _db.session.add(
            Label(
                user_id=user_id,
                message_id=message_id,
                lane=lane,
                predicted_lane=predicted_lane,
                source="correct",
            )
        )

    # Add to corrected_mail for few-shot
    msg = _db.session.query(_Message).filter_by(id=message_id).first()
    if msg:
        _db.session.add(
            CorrectedMail(
                user_id=user_id,
                message_id=message_id,
                lane=lane,
                subject=subject or "",
                sender_domain=domain,
                body_text=msg.snippet or "",
            )
        )

    # Update or create learned rule
    # Try email first, then domain
    for target_type, target_value in (("sender", email), ("domain", domain)):
        if not target_value:
            continue
        rule = (
            _db.session.query(LearnedRule)
            .filter_by(
                user_id=user_id,
                target_type=target_type,
                target_value=target_value,
                subject_pattern=subject_pattern,
            )
            .first()
        )
        if rule is None:
            rule = LearnedRule(
                user_id=user_id,
                target_type=target_type,
                target_value=target_value,
                subject_pattern=subject_pattern,
                lane=lane,
                correction_count=1,
                confirmed=False,
            )
            _db.session.add(rule)
        else:
            if rule.lane == lane:
                rule.correction_count = (rule.correction_count or 0) + 1
                if rule.correction_count >= 2:
                    rule.confirmed = True
            else:
                # Conflicting correction resets progress toward the new lane.
                rule.lane = lane
                rule.correction_count = 1
                rule.confirmed = False
            _db.session.add(rule)
        _db.session.flush()
        # Only create one rule per correction (email takes priority over domain)
        break


def get_learned_rule(
    user_id: str,
    from_email: str | None,
    subject: str | None = None,
) -> LearnedRule | None:
    """Get a confirmed learned rule for a sender/domain + subject pattern."""
    email, domain, subject_pattern = _key_parts(from_email, subject)
    # Try email + subject_pattern first, then domain + subject_pattern
    for target_type, target_value in (("sender", email), ("domain", domain)):
        if not target_value:
            continue
        rule = (
            db.session.query(LearnedRule)
            .filter_by(
                user_id=user_id,
                target_type=target_type,
                target_value=target_value,
                subject_pattern=subject_pattern,
                confirmed=True,
            )
            .first()
        )
        if rule is not None:
            return rule
    # Try without subject_pattern
    for target_type, target_value in (("sender", email), ("domain", domain)):
        if not target_value:
            continue
        rule = (
            db.session.query(LearnedRule)
            .filter_by(
                user_id=user_id,
                target_type=target_type,
                target_value=target_value,
                subject_pattern=None,
                confirmed=True,
            )
            .first()
        )
        if rule is not None:
            return rule
    return None


def get_learned_rules(user_id: str) -> list[LearnedRule]:
    """Get all confirmed learned rules for a user (for Settings UI)."""
    return (
        db.session.query(LearnedRule)
        .filter_by(user_id=user_id, confirmed=True)
        .all()
    )


def delete_learned_rule(user_id: str, rule_id: str) -> bool:
    """Delete a learned rule."""
    rule = (
        db.session.query(LearnedRule)
        .filter_by(id=rule_id, user_id=user_id)
        .first()
    )
    if rule is None:
        return False
    db.session.delete(rule)
    db.session.commit()
    return True
