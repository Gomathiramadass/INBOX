"""Accounts blueprint — multi-account OAuth (step 5).

Endpoints:
  GET    /accounts/connect/google      -> Google consent URL
  GET    /accounts/callback/google    -> OAuth callback (redirects to app)
  GET    /accounts                    -> list accounts for the user
  POST   /accounts/<id>/activate      -> switch the active account
  POST   /accounts/<id>/sync          -> kick off a sync job
  GET    /jobs/<id>                   -> {state, percent}
  DELETE /accounts/<id>               -> revoke + delete one account's data
"""
from __future__ import annotations

import uuid
from datetime import datetime, timedelta, timezone

from flask import Blueprint, current_app, jsonify, make_response, redirect, request
from flask_jwt_extended import create_access_token, get_jwt_identity, jwt_required, set_access_cookies
from sqlalchemy import delete, func, select
from argon2 import PasswordHasher

from ..extensions import db
from ..models import (
    Account,
    ActivityLog,
    AiTriageCache,
    CalendarEvent,
    CorrectedMail,
    Draft,
    DraftEdit,
    Label,
    Message,
    Outbox,
    PendingSend,
    Reminder,
    Settings,
    SlotProposal,
    Task,
    Thread,
    User,
)
from ..schemas.accounts import (
    AccountOut,
    ConnectResponse,
    JobResponse,
    SyncResponse,
)
from ..services.audit import log_action
from app.services.encryption import decrypt_token, encrypt_token
from app.services.oauth import authorization_url, exchange_code, gmail_profile, resolve_frontend_origin, revoke
from app.jobs.sync import SYNC_JOBS, schedule_sync
from .auth import session_hint_max_age

bp = Blueprint("accounts", __name__)
ph = PasswordHasher()

# OAuth CSRF states: state -> user_id (single-process dev server).
# Keyed by state (not user_id) so the callback can identify the user
# without relying on the JWT cookie, which browsers often drop on the
# cross-site redirect back from Google's account picker.
CONNECT_STATES: dict[str, str] = {}


def _err(code: str, message: str, status: int = 400):
    return jsonify({"error": {"code": code, "message": message}}), status


def _account_for_user(user_id: str, account_id: str) -> Account | None:
    return (
        db.session.query(Account)
        .filter(Account.id == account_id, Account.user_id == user_id)
        .first()
    )


@bp.get("/accounts/connect/google")
@jwt_required()
def connect_google():
    user_id = get_jwt_identity()
    if not current_app.config.get("GOOGLE_CLIENT_ID"):
        return _err("not_configured", "Google OAuth is not configured.", 503)
    state = str(uuid.uuid4())
    CONNECT_STATES[state] = user_id
    auth_url = authorization_url(state)
    log_action(user_id, "oauth_connect_started", "google")
    return (
        jsonify(ConnectResponse(auth_url=auth_url, state=state).model_dump()),
        200,
    )


@bp.get("/accounts/callback/google")
def callback_google():
    state = request.args.get("state")
    code = request.args.get("code")
    error = request.args.get("error")
    frontend = resolve_frontend_origin().rstrip("/")
    if error:
        log_action("unknown", "oauth_cancelled", f"google: {error}")
        return redirect(f"{frontend}/?google_error={error}")
    # Identify the user from the OAuth state token (the JWT cookie is often
    # not sent by browsers on the cross-site redirect back from Google).
    # A stored value of None means this is a sign-in flow: the user is not
    # yet known and will be found/created by their Google email.
    is_signin_flow = False
    if state and state in CONNECT_STATES:
        user_id = CONNECT_STATES.pop(state)
        is_signin_flow = (user_id is None)
    else:
        log_action("unknown", "oauth_state_mismatch", f"google: state={state}")
        return redirect(f"{frontend}/?google_error=state_expired")
    if not code:
        return _err("invalid_request", "Missing authorization code.", 400)

    try:
        token = exchange_code(code, state)
        profile = gmail_profile(token["access_token"])
    except Exception as exc:  # never leak tokens or secrets
        log_action(
            user_id or "unknown",
            "oauth_callback_failed",
            f"google: {type(exc).__name__}: {str(exc)}",
        )
        print(f"OAUTH ERROR: {exc}")  # Print to console for debugging
        return _err("oauth_failed", f"Could not complete Google sign-in: {str(exc)[:100]}", 400)

    email = profile.get("emailAddress") or ""

    # Sign-in flow: find existing user by Google email, or create one.
    if is_signin_flow and not user_id:
        user = db.session.execute(
            select(User).filter_by(email=email)
        ).scalar_one_or_none()
        if user is None:
            user = User(
                email=email,
                name=email.split("@")[0],
                password_hash=ph.hash(str(uuid.uuid4())),  # unusable; OAuth only
            )
            db.session.add(user)
            db.session.flush()
            db.session.add(Settings(user_id=user.id, access_level="read_draft_send"))
            log_action(
                str(user.id), "oauth_signin_user_created", f"google account {email}"
            )
        else:
            log_action(
                str(user.id), "oauth_signin_user_found", f"google account {email}"
            )
        user_id = str(user.id)

    account = (
        db.session.query(Account)
        .filter(Account.user_id == user_id, Account.provider == "google", Account.email == email)
        .first()
    )
    is_new = account is None
    if account is None:
        account = Account(
            user_id=user_id,
            provider="google",
            email=email,
            status="connected",
        )
        db.session.add(account)
        db.session.flush()

    account.token_enc = encrypt_token(token["access_token"])
    if token.get("refresh_token"):
        account.refresh_token_enc = encrypt_token(token["refresh_token"])
    account.scopes = token.get("scope") or "https://www.googleapis.com/auth/gmail.readonly"
    expires_in = token.get("expires_in")
    if expires_in:
        account.token_expiry = datetime.now(timezone.utc) + timedelta(seconds=int(expires_in))
    account.status = "connected"
    account.auto_sync = True
    db.session.add(account)

    # Make the newly connected account active so the inbox immediately shows
    # its mail instead of the seeded demo account.
    settings = db.session.query(Settings).filter_by(user_id=user_id).first()
    if settings is None:
        settings = Settings(user_id=user_id)
        db.session.add(settings)
        db.session.flush()
    settings.active_account_id = account.id

    db.session.commit()

    log_action(
        user_id,
        "oauth_connected",
        f"google account {email} (new={is_new})",
        approved_by_user=True,
    )

    # Kick off the first sync in the background.
    try:
        app = current_app._get_current_object()
        schedule_sync(app, user_id, account.id)
    except Exception as exc:  # sync failure must not break the connect flow
        log_action(user_id, "sync_schedule_failed", f"account {account.id}: {type(exc).__name__}")

    # Issue a fresh session cookie so the frontend's whoami() works right after
    # the cross-site redirect back from Google (browsers often drop the JWT
    # cookie on that navigation).
    access_token = create_access_token(identity=str(user_id))
    resp = make_response(redirect(f"{frontend}/?google_connected=1"))
    set_access_cookies(resp, access_token)
    resp.set_cookie("ip_session", "1", httponly=False, samesite="Lax", path="/", max_age=session_hint_max_age())
    return resp


@bp.get("/accounts")
@jwt_required()
def list_accounts():
    user_id = get_jwt_identity()
    accounts = (
        db.session.query(Account)
        .filter(Account.user_id == user_id)
        .order_by(Account.created_at.desc())
        .all()
    )
    out = []
    for account in accounts:
        message_count = (
            db.session.query(func.count(Message.id))
            .filter(Message.account_id == account.id)
            .scalar()
        )
        out.append(
            AccountOut(
                id=account.id,
                provider=account.provider,
                email=account.email,
                status=account.status,
                scopes=account.scopes,
                last_sync=account.last_sync.isoformat() if account.last_sync else None,
                auto_sync=account.auto_sync,
                message_count=message_count or 0,
                is_google=account.provider == "google",
            ).model_dump()
        )
    return jsonify({"accounts": out}), 200


@bp.post("/accounts/<string:account_id>/activate")
@jwt_required()
def activate_account(account_id: str):
    user_id = get_jwt_identity()
    account = _account_for_user(user_id, account_id)
    if not account:
        return _err("not_found", "Account not found.", 404)

    settings = db.session.get(Settings, user_id)
    if settings is None:
        settings = Settings(user_id=user_id)
        db.session.add(settings)
        db.session.flush()
    settings.active_account_id = account.id
    db.session.add(settings)
    db.session.commit()

    log_action(user_id, "account_activated", f"account {account_id}")
    return jsonify({"active_account_id": account.id}), 200


@bp.post("/accounts/<string:account_id>/sync")
@jwt_required()
def sync_account_endpoint(account_id: str):
    user_id = get_jwt_identity()
    account = _account_for_user(user_id, account_id)
    if not account:
        return _err("not_found", "Account not found.", 404)
    if account.provider != "google":
        return _err("not_google_account", "Only Google accounts can be synced.", 400)

    app = current_app._get_current_object()
    job_id = schedule_sync(app, user_id, account_id)
    return SyncResponse(job_id=job_id).model_dump(), 200


@bp.get("/jobs/<string:job_id>")
@jwt_required()
def get_job_status(job_id: str):
    user_id = get_jwt_identity()
    job = SYNC_JOBS.get(job_id)
    if not job or (job.get("user_id") and job["user_id"] != user_id):
        return _err("not_found", "Job not found.", 404)
    return (
        JobResponse(
            state=job["state"],
            percent=job["percent"],
            error=job.get("error"),
            synced=int(job.get("synced", 0)),
        ).model_dump(),
        200,
    )


@bp.delete("/accounts/<string:account_id>")
@jwt_required()
def delete_account(account_id: str):
    user_id = get_jwt_identity()
    account = _account_for_user(user_id, account_id)
    if not account:
        return _err("not_found", "Account not found.", 404)

    # Revoke the refresh token at Google (best effort).
    refresh = decrypt_token(account.refresh_token_enc)
    if refresh:
        revoke(refresh)

    message_ids = (
        db.session.query(Message.id).filter(Message.account_id == account_id).all()
    )
    message_id_list = [row[0] for row in message_ids]
    draft_ids = (
        db.session.query(Draft.id).filter(Draft.account_id == account_id).all()
    )
    draft_id_list = [row[0] for row in draft_ids]

    # Children first, then parents.
    if message_id_list:
        db.session.execute(delete(Label).where(Label.message_id.in_(message_id_list)))
        db.session.execute(delete(CorrectedMail).where(CorrectedMail.message_id.in_(message_id_list)))
        db.session.execute(delete(Reminder).where(Reminder.message_id.in_(message_id_list)))
        db.session.execute(delete(SlotProposal).where(SlotProposal.message_id.in_(message_id_list)))
        db.session.execute(delete(AiTriageCache).where(AiTriageCache.message_id.in_(message_id_list)))
        db.session.execute(delete(Message).where(Message.id.in_(message_id_list)))
    if draft_id_list:
        db.session.execute(delete(DraftEdit).where(DraftEdit.draft_id.in_(draft_id_list)))
        db.session.execute(delete(PendingSend).where(PendingSend.draft_id.in_(draft_id_list)))
        db.session.execute(delete(Outbox).where(Outbox.draft_id.in_(draft_id_list)))
        db.session.execute(delete(Draft).where(Draft.id.in_(draft_id_list)))
    db.session.execute(delete(Task).where(Task.account_id == account_id))
    db.session.execute(delete(CalendarEvent).where(CalendarEvent.account_id == account_id))
    db.session.execute(delete(Thread).where(Thread.account_id == account_id))
    db.session.execute(delete(Account).where(Account.id == account_id))

    # Clear the active account if it was the one deleted.
    settings = db.session.get(Settings, user_id)
    if settings and settings.active_account_id == account_id:
        settings.active_account_id = None
        db.session.add(settings)

    db.session.commit()
    log_action(user_id, "account_deleted", f"account {account_id}", approved_by_user=True)
    return jsonify({"message": "Account removed."}), 200
