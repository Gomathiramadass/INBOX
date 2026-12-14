"""Google OAuth 2.0 code flow (authlib).

``gmail.readonly`` is required to read mail. ``gmail.send`` is requested in the
same consent so approved replies and new messages can leave through Gmail.
"""
from __future__ import annotations

from authlib.integrations.requests_client import OAuth2Session
from flask import current_app

GOOGLE_AUTH_URI = "https://accounts.google.com/o/oauth2/v2/auth"
GOOGLE_TOKEN_URI = "https://oauth2.googleapis.com/token"
GOOGLE_REVOKE_URI = "https://oauth2.googleapis.com/revoke"
GMAIL_PROFILE_URI = "https://gmail.googleapis.com/gmail/v1/users/me/profile"

READONLY_SCOPE = "https://www.googleapis.com/auth/gmail.readonly"
SEND_SCOPE = "https://www.googleapis.com/auth/gmail.send"


def _requested_scope() -> str:
    """Scopes requested at connect time: read the inbox and send replies."""
    return f"{READONLY_SCOPE} {SEND_SCOPE}"



def _client_config() -> tuple[str, str, str]:
    return (
        current_app.config.get("GOOGLE_CLIENT_ID", ""),
        current_app.config.get("GOOGLE_CLIENT_SECRET", ""),
        current_app.config.get("GOOGLE_REDIRECT_URI", ""),
    )


def _flow(
    redirect_uri: str | None = None,
    scope: str = READONLY_SCOPE,
    state: str | None = None,
) -> OAuth2Session:
    client_id, client_secret, redirect_uri_default = _client_config()
    return OAuth2Session(
        client_id=client_id,
        client_secret=client_secret,
        scope=scope,
        redirect_uri=redirect_uri or redirect_uri_default,
        state=state,
    )


def authorization_url(state: str) -> str:
    """Return the Google consent URL for the given CSRF state.

    ``state`` must be passed to ``create_authorization_url`` explicitly:
    otherwise Authlib generates its own random state, and the value stored in
    CONNECT_STATES would never match the one Google sends back.
    """
    session = _flow(scope=_requested_scope())
    uri, _ = session.create_authorization_url(
        GOOGLE_AUTH_URI,
        state=state,
        access_type="offline",
        prompt="consent",
        include_granted_scopes="true",
    )
    return uri


def exchange_code(code: str, state: str | None = None) -> dict:
    """Exchange an authorization code for tokens. Returns the token dict."""
    session = _flow(scope=_requested_scope(), state=state)
    token = session.fetch_token(
        GOOGLE_TOKEN_URI,
        code=code,
        authorization_response=None,
    )
    return dict(token)


def gmail_profile(access_token: str) -> dict:
    """Fetch the Gmail profile (emailAddress) for a ``gmail.readonly`` token.

    Gmail's profile endpoint is used instead of the OpenID ``userinfo``
    endpoint because it works with the single ``gmail.readonly`` scope we
    request — no extra ``openid``/``email`` permissions are needed.
    """
    session = OAuth2Session(token={"access_token": access_token})
    resp = session.get(GMAIL_PROFILE_URI)
    resp.raise_for_status()
    return resp.json()


def revoke(token: str) -> None:
    """Best-effort token revocation at Google. Failures are ignored."""
    try:
        client_id, client_secret, _ = _client_config()
        session = OAuth2Session(client_id=client_id, client_secret=client_secret)
        session.post(
            GOOGLE_REVOKE_URI,
            data={"token": token},
            headers={"Content-Type": "application/x-www-form-urlencoded"},
        )
    except Exception:
        pass


def add_send_scope() -> str:
    """Scope string used when upgrading an account to send."""
    return f"{READONLY_SCOPE} {SEND_SCOPE}"
