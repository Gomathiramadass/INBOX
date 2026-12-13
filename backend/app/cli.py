"""Flask CLI seed command — loads the six demo emails from InboxPilot.html."""
from __future__ import annotations

import click
from flask import current_app
from flask.cli import with_appcontext
from datetime import datetime, timezone, timedelta

from sqlalchemy import select, update, delete

from app.extensions import db
from app.models import (
    AiTriageCache,
    Account,
    Draft,
    Message,
    Outbox,
    Reminder,
    Settings,
    Thread,
    User,
)
from app.services.triage import triage_message
from app.api.mail import _sse_publish

# The six demo emails from InboxPilot.html (E array)
DEMO_EMAILS = [
    {
        "category": 0,
        "from_name": "Maya Ortiz",
        "from_email": "maya@client.com",
        "subject": "Q3 contract renewal",
        "snippet": "Maya needs the signed renewal by Friday and asks about a 5% discount.",
        "summary": "Maya needs the signed renewal by Friday and asks about a 5% discount.",
        "asks": ["Sign by Fri", "Discount"],
        "received_offset": -1,
    },
    {
        "category": 1,
        "from_name": "Dev Patel",
        "from_email": "dev@company.com",
        "subject": "Can we move Thursday?",
        "snippet": "Dev wants to move the launch review to Thursday.",
        "summary": "Dev wants to move the launch review to Thursday.",
        "asks": ["Thursday call"],
        "received_offset": -2,
    },
    {
        "category": 1,
        "from_name": "Lena Fischer",
        "from_email": "lena@vendor.com",
        "subject": "Invoice 4021 question",
        "snippet": "Lena asks whether invoice 4021 is shown before tax.",
        "summary": "Lena asks whether invoice 4021 is shown before tax.",
        "asks": ["Tax answer"],
        "received_offset": -3,
    },
    {
        "category": 2,
        "from_name": "Stripe",
        "from_email": "receipts@stripe.com",
        "subject": "Your payout is on its way",
        "snippet": "A payout was initiated to your bank. No action needed.",
        "summary": "A payout was initiated to your bank. No action needed.",
        "asks": ["None"],
        "received_offset": -4,
    },
    {
        "category": 3,
        "from_name": "Product Weekly",
        "from_email": "newsletter@productweekly.com",
        "subject": "Ten launches you missed",
        "snippet": "Newsletter digest. Nothing to act on.",
        "summary": "Newsletter digest. Nothing to act on.",
        "asks": ["None"],
        "received_offset": -5,
    },
    {
        "category": 4,
        "from_name": "Office Admin",
        "from_email": "admin@office.com",
        "subject": "Friday lunch poll",
        "snippet": "Optional lunch poll.",
        "summary": "Optional lunch poll.",
        "asks": ["Vote"],
        "received_offset": -6,
    },
]


def _seed_user(email: str) -> User:
    from argon2 import PasswordHasher

    ph = PasswordHasher()

    user = db.session.execute(
        select(User).filter_by(email=email)
    ).scalar_one_or_none()
    if user:
        return user
    user = User(
        email=email,
        name=email.split("@")[0],
        password_hash=ph.hash("password123"),
    )
    db.session.add(user)
    db.session.flush()
    db.session.add(Settings(user_id=user.id, access_level="read_draft"))
    return user


@click.command("seed")
@click.option("--email", default="demo@example.com", help="User email to seed mail for")
@with_appcontext
def seed(email: str):
    """Load the six demo emails from InboxPilot.html for a given user."""
    seed_database(email, include_followup=True)
    click.echo(f"Seeded {len(DEMO_EMAILS)} demo emails for user {email} (id={_get_user_id(email)})")


@click.command("backfill-bodies")
@click.option("--email", default=None, help="Only backfill this user's mail")
@click.option("--limit", default=200, type=int, help="Maximum messages to re-fetch")
@with_appcontext
def backfill_bodies_cmd(email: str | None, limit: int):
    """Fetch the full body of mail synced before bodies were stored."""
    from app.services.sync import backfill_bodies

    user_id = _get_user_id(email) if email else None
    result = backfill_bodies(current_app, user_id=user_id, limit=limit)
    click.echo(
        f"Backfilled {result['filled']} of {result['scanned']} messages."
    )


@click.command("recompute-summaries")
@click.option("--email", default=None, help="Only recompute for this user")
@with_appcontext
def recompute_summaries_cmd(email: str | None):
    """Re-compute summaries for all messages using full body (no AI re-call)."""
    from app.services.triage import _summary_from_body
    from app.services.body_cleaner import clean_body
    from app.services.triage import _body_source

    user_id = _get_user_id(email) if email else None
    q = db.session.query(Message)
    if user_id:
        q = q.filter(Message.user_id == user_id)
    rows = q.all()
    updated = 0
    for message in rows:
        body_text = clean_body(_body_source(message), max_chars=6000)
        new_summary = _summary_from_body(body_text) or (message.snippet or "")[:2000] or None
        if new_summary != message.summary:
            message.summary = new_summary
            updated += 1
    db.session.commit()
    click.echo(f"Recomputed summaries for {updated} of {len(rows)} messages.")


def _get_user_id(email: str) -> str:
    user = db.session.execute(select(User).filter_by(email=email)).scalar_one_or_none()
    return user.id if user else "unknown"


def _demo_setting(key: str, default: str = "") -> str:
    """Read a demo setting from app config (which reflects .env).

    Tests override ``app.config`` directly; we never read ``os.environ`` here
    so a stale variable in the shell cannot leak into a test.
    """
    value = current_app.config.get(key, default)
    if value is None:
        value = default
    return str(value).strip()


def _demo_enabled() -> bool:
    """DEMO_MODE is a plain opt-in flag; anything else means off."""
    return _demo_setting("DEMO_MODE", "false").lower() in (
        "1",
        "true",
        "yes",
        "on",
    )


@click.command("seed-demo")
@with_appcontext
def seed_demo():
    """Create or reset the demo account. Requires DEMO_MODE=true."""
    if not _demo_enabled():
        raise click.ClickException(
            "Refusing to run: set DEMO_MODE=true in .env first."
        )

    email = _demo_setting("DEMO_EMAIL", "admin@inboxpilot.demo")
    password = _demo_setting("DEMO_PASSWORD")

    if not email:
        raise click.ClickException("DEMO_EMAIL is empty. Set it in .env.")
    if not password:
        raise click.ClickException(
            "DEMO_PASSWORD is empty. Set it in .env (never commit the password)."
        )

    from argon2 import PasswordHasher

    user = seed_database(email, include_followup=True)
    user.password_hash = PasswordHasher().hash(password)

    settings = db.session.get(Settings, user.id)
    if settings is None:
        settings = Settings(user_id=user.id)
        db.session.add(settings)
    settings.access_level = "read_draft_send"

    db.session.add(user)
    db.session.commit()

    click.echo(f"Demo account ready for {email} (id={user.id})")
    click.echo("Demo password is in .env (DEMO_PASSWORD).")


@click.command("seed-test-users")
@click.option(
    "--password",
    default="password123",
    help="Password to set for all test users",
)
@with_appcontext
def seed_test_users(password: str):
    """Create multiple test users with seeded demo emails.

    Creates three test users (alice, bob, charlie) each with the six demo
    emails seeded. Useful for testing multi-user isolation. Passwords are
    set to the value of --password (default: password123).
    """
    from argon2 import PasswordHasher

    ph = PasswordHasher()

    test_users = [
        ("alice@test.inboxpilot.demo", "Alice"),
        ("bob@test.inboxpilot.demo", "Bob"),
        ("charlie@test.inboxpilot.demo", "Charlie"),
    ]

    for email, name in test_users:
        user = seed_database(email, include_followup=True)
        user.password_hash = ph.hash(password)

        settings = db.session.get(Settings, user.id)
        if settings is None:
            settings = Settings(user_id=user.id)
            db.session.add(settings)
        settings.access_level = "read_draft_send"

        db.session.add(user)
        db.session.commit()

        click.echo(
            f"Test user ready: {email} (id={user.id}, password='{password}')"
        )


def seed_database(email: str = "demo@example.com", include_followup: bool = False) -> User:
    """Seed demo emails for a user. Callable directly from tests or CLI.

    Idempotent: any existing demo account for the user is replaced so the
    inbox always contains exactly the six E-array emails (no duplicates).

    ``include_followup`` adds one old sent reply so the demo also shows a
    no-reply reminder. Tests that assert on the outbox leave it off.
    """
    user = _seed_user(email)
    db.session.commit()

    # Defensive backfill: legacy messages created before user_id was set.
    demo_account_ids = select(Account.id).where(Account.user_id == user.id)
    demo_thread_ids = select(Thread.id).where(Thread.account_id.in_(demo_account_ids))
    db.session.execute(
        update(Message)
        .where(Message.user_id.is_(None), Message.thread_id.in_(demo_thread_ids))
        .values(user_id=user.id)
    )

    # Reset demo mail so re-seeding does not accumulate messages.
    existing_accounts = db.session.execute(
        select(Account).filter_by(user_id=user.id, provider="demo")
    ).scalars().all()

    old_thread_ids = select(Thread.id).where(
        Thread.account_id.in_([a.id for a in existing_accounts])
    )
    old_message_ids = select(Message.id).where(
        Message.thread_id.in_(old_thread_ids)
    )
    if existing_accounts:
        old_draft_ids = select(Draft.id).where(
            Draft.user_id == user.id,
            Draft.message_id.in_(old_message_ids),
        )
        db.session.execute(delete(Outbox).where(Outbox.draft_id.in_(old_draft_ids)))
        db.session.execute(
            delete(Reminder).where(Reminder.message_id.in_(old_message_ids))
        )
        db.session.execute(
            delete(AiTriageCache).where(
                AiTriageCache.message_id.in_(old_message_ids)
            )
        )
    for acct in existing_accounts:
        db.session.delete(acct)
    db.session.flush()

    account = Account(
        user_id=user.id,
        provider="demo",
        email=email,
        status="active",
    )
    db.session.add(account)
    db.session.flush()

    now = datetime.now(timezone.utc)
    for i, em in enumerate(DEMO_EMAILS):
        received = now + timedelta(hours=em["received_offset"])
        thread = Thread(
            account_id=account.id,
            subject=em["subject"],
            summary=em["summary"],
            last_message_at=received,
        )
        db.session.add(thread)
        db.session.flush()
        msg = Message(
            thread_id=thread.id,
            user_id=user.id,
            account_id=account.id,
            from_name=em["from_name"],
            from_email=em["from_email"],
            snippet=em["snippet"],
            category=em["category"],
            confidence=0.9,
            received_at=received,
            archived=False,
        )
        db.session.add(msg)
        db.session.flush()

        # Run triage on the seeded message
        triage_message(msg, user.id)

        # Publish SSE event for new mail arrival
        _sse_publish(
            user.id,
            {
                "type": "new_mail",
                "message": {
                    "id": msg.id,
                    "thread_id": msg.thread_id,
                    "from_name": msg.from_name,
                    "from_email": msg.from_email,
                    "snippet": msg.snippet,
                    "category": msg.category,
                    "confidence": msg.confidence,
                    "received_at": msg.received_at.isoformat() if msg.received_at else None,
                    "archived": msg.archived,
                },
            }
        )

    db.session.commit()

    # The demo (only) account is the active account for the inbox.
    settings = db.session.get(Settings, user.id)
    if settings is None:
        settings = Settings(user_id=user.id)
        db.session.add(settings)
    settings.active_account_id = account.id
    db.session.commit()

    if include_followup:
        _seed_followup(user, now)

    return user


def _seed_followup(user: User, now: datetime) -> None:
    """Create one old sent reply so the demo shows a no-reply follow-up."""
    from app.jobs.reminders import check_followups_for_user

    message = (
        db.session.query(Message)
        .filter(Message.user_id == user.id, Message.from_email == "maya@client.com")
        .first()
    )
    if message is None:
        return

    settings = db.session.get(Settings, user.id)
    window = max(1, int(settings.followup_days or 3)) if settings else 3
    sent_at = now - timedelta(days=window + 2)

    subject = message.thread.subject if message.thread else "your last email"
    draft = Draft(
        message_id=message.id,
        user_id=user.id,
        account_id=message.account_id,
        version=1,
        body=(
            f"Hi {message.from_name},\n\n"
            "Just checking in on this. Let me know if you need anything from me.\n\n"
            f"Thanks,\n{user.name}"
        ),
        status="sent",
        created_at=sent_at,
    )
    db.session.add(draft)
    db.session.flush()

    db.session.add(
        Outbox(
            user_id=user.id,
            draft_id=draft.id,
            to=message.from_email,
            subject=f"Re: {subject}" if subject else "Re: your last email",
            body=draft.body,
            created_at=sent_at,
        )
    )
    db.session.commit()

    check_followups_for_user(user.id)
