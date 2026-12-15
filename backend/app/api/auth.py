"""Auth blueprint — register, login, logout, me."""
from __future__ import annotations

import uuid
from flask import Blueprint, jsonify, request, make_response, current_app
from flask_jwt_extended import (
    create_access_token,
    set_access_cookies,
    unset_jwt_cookies,
    jwt_required,
    get_jwt,
    get_jwt_identity,
)
from sqlalchemy import select
from argon2 import PasswordHasher

from ..services.audit import log_action
from app.services.oauth import authorization_url

ph = PasswordHasher()

from ..extensions import db, limiter
from ..models import User, Settings
from ..schemas.auth import RegisterRequest, LoginRequest, AuthResponse

bp = Blueprint("auth", __name__)


def _err(code: str, message: str, status: int = 400):
    return jsonify({"error": {"code": code, "message": message}}), status


def session_hint_max_age() -> int:
    """Max-Age for the non-HttpOnly `ip_session` hint cookie.

    It must live as long as the JWT access cookie; otherwise a browser restart
    (which drops session cookies) makes the UI show the login modal even
    though the JWT cookie is still valid.
    """
    days = int(current_app.config.get("SESSION_LIFETIME_DAYS", 30) or 30)
    return days * 24 * 60 * 60


@bp.get("/config")
def config():
    """Public client hints. No secrets are returned.

    The sign-in modal uses ``demo_mode`` to decide whether to show the
    "Use demo account" shortcut, and ``demo_email`` to fill the email field.
    The password is never returned.
    """
    demo_mode = str(current_app.config.get("DEMO_MODE", "false")).strip().lower()
    enabled = demo_mode in ("1", "true", "yes", "on")

    payload = {"demo_mode": enabled}
    if enabled:
        payload["demo_email"] = current_app.config.get(
            "DEMO_EMAIL", "admin@inboxpilot.demo"
        )
    return jsonify(payload), 200


@bp.post("/register")
@limiter.limit("5 per minute")
def register():
    try:
        data = RegisterRequest(**request.get_json(force=True) or {})
    except Exception as exc:
        return _err("invalid_request", str(exc) or "Invalid request body.", 400)

    existing = db.session.execute(
        select(User).filter_by(email=data.email)
    ).scalar_one_or_none()
    if existing:
        return _err("email_exists", "An account with that email already exists.", 409)

    user = User(
        email=data.email,
        name=data.name,
        password_hash=ph.hash(data.password),
    )
    db.session.add(user)
    db.session.flush()  # ensure user.id exists before creating Settings

    settings = Settings(user_id=user.id, access_level="read_draft")
    db.session.add(settings)

    db.session.commit()

    log_action(user.id, "register", "Account created", approved_by_user=True)

    access_token = create_access_token(identity=str(user.id))
    resp = make_response(
        jsonify(
            AuthResponse(
                user=user.to_dict(),
                settings=settings.to_dict(),
            ).model_dump()
        )
    )
    set_access_cookies(resp, access_token)
    resp.set_cookie(
        "ip_session", "1", httponly=False, samesite="Lax", path="/",
        max_age=session_hint_max_age(),
    )
    return resp, 201


@bp.post("/login")
@limiter.limit("5 per minute")
def login():
    try:
        data = LoginRequest(**request.get_json(force=True) or {})
    except Exception as exc:
        return _err("invalid_request", str(exc) or "Invalid request body.", 400)

    user = db.session.execute(
        select(User).filter_by(email=data.email)
    ).scalar_one_or_none()
    if not user:
        return _err("invalid_credentials", "Invalid email or password.", 401)
    try:
        ph.verify(user.password_hash, data.password)
    except Exception:
        return _err("invalid_credentials", "Invalid email or password.", 401)

    if not user.is_active:
        return _err("account_inactive", "This account is inactive.", 403)

    access_token = create_access_token(identity=str(user.id))
    resp = make_response(
        jsonify(
            AuthResponse(
                user=user.to_dict(),
                settings=user.settings.to_dict() if user.settings else None,
            ).model_dump()
        )
    )
    set_access_cookies(resp, access_token)
    resp.set_cookie(
        "ip_session", "1", httponly=False, samesite="Lax", path="/",
        max_age=session_hint_max_age(),
    )
    return resp, 200


@bp.post("/logout")
@jwt_required()
def logout():
    user_id = get_jwt_identity()
    log_action(user_id, "logout", "Session cleared", approved_by_user=True)
    resp = make_response(jsonify({"message": "Signed out."}))
    unset_jwt_cookies(resp)
    resp.delete_cookie("ip_session", path="/")
    return resp, 200


@bp.get("/me")
@jwt_required()
def me():
    user_id = get_jwt_identity()
    user = db.session.get(User, user_id)
    if not user:
        return _err("not_found", "User not found.", 404)

    payload = AuthResponse(
        user=user.to_dict(),
        settings=user.settings.to_dict() if user.settings else None,
    ).model_dump()
    # Clients may read the CSRF token from either the `csrf_access_token`
    # cookie or this response; the header must match for mutating requests.
    payload["csrf_token"] = get_jwt().get("csrf")
    return jsonify(payload), 200


@bp.get("/oauth/google")
def oauth_google():
    """Initiate Google OAuth for sign-in (no existing session required).

    Stores the state with a ``None`` user_id so the callback knows this is a
    sign-in flow: the user will be found or created by their Google email.
    """
    if not current_app.config.get("GOOGLE_CLIENT_ID"):
        return _err("not_configured", "Google OAuth is not configured.", 503)

    from .accounts import CONNECT_STATES  # lazy import to avoid circular import

    state = str(uuid.uuid4())
    CONNECT_STATES[state] = None  # None = sign-in flow, user not yet known
    auth_url = authorization_url(state)
    log_action("unknown", "oauth_signin_started", "google")
    return jsonify({"auth_url": auth_url, "state": state}), 200
