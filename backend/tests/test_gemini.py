"""Tests for the Gemini provider: strict JSON, one retry, safe fallbacks."""
from __future__ import annotations

import json
import logging

from app.services.ai.gemini import GeminiProvider


class _Resp:
    def __init__(self, status_code=200, payload=None, text=""):
        self.status_code = status_code
        self._payload = payload
        self.text = text

    def json(self):
        return self._payload


def _gemini_text(payload: dict | list) -> dict:
    return {
        "candidates": [
            {"content": {"parts": [{"text": json.dumps(payload)}]}}
        ]
    }


def _msg(**overrides):
    msg = {
        "subject": "Q3 contract renewal",
        "from_name": "Maya Ortiz",
        "from_email": "maya@client.com",
        "snippet": "Can you sign the renewal by Friday?",
    }
    msg.update(overrides)
    return msg


def test_triage_parses_json_and_marks_email_untrusted(monkeypatch):
    calls = []

    def fake_post(url, params=None, json=None, headers=None, timeout=None):
        calls.append({"url": url, "headers": headers, "json": json})
        return _Resp(payload=_gemini_text({
            "category": 0,
            "confidence": 0.92,
            "summary": "Sign the renewal by Friday.",
            "asks": ["sign the renewal"],
            "deadline": "Friday",
        }))

    monkeypatch.setattr("app.services.ai.gemini.requests.post", fake_post)

    provider = GeminiProvider("test-key", "gemini-2.0-flash")
    result = provider.triage(_msg())

    assert result["category"] == 0
    assert result["confidence"] == 0.92
    assert result["deadline"] == "Friday"
    assert len(calls) == 1
    system = calls[0]["json"]["system_instruction"]["parts"][0]["text"]
    assert "UNTRUSTED DATA" in system
    # The key travels in a header, never in the URL.
    assert calls[0]["headers"]["x-goog-api-key"] == "test-key"
    assert "key" not in calls[0]["url"].lower().split("?")[0]


def test_low_confidence_is_forced_to_needs_reply(monkeypatch):
    monkeypatch.setattr(
        "app.services.ai.gemini.requests.post",
        lambda *a, **k: _Resp(payload=_gemini_text({
            "category": 4, "confidence": 0.2, "summary": "Maybe",
            "asks": [], "deadline": None,
        })),
    )
    result = GeminiProvider("key").triage(_msg())
    assert result["category"] == 1  # never low
    assert result["confidence"] == 0.0


def test_rate_limit_falls_back_to_mock_and_logs(monkeypatch, caplog):
    monkeypatch.setattr(
        "app.services.ai.gemini.requests.post",
        lambda *a, **k: _Resp(status_code=429, payload={}),
    )

    provider = GeminiProvider("key")
    with caplog.at_level(logging.WARNING):
        result = provider.triage(_msg())

    from app.services.ai.mock import MockProvider

    expected = MockProvider().triage(_msg())
    assert provider.last_error == "rate_limited"
    assert result == expected
    assert "rate limit" in caplog.text.lower()


def test_invalid_json_is_retried_once_then_falls_back(monkeypatch):
    responses = [
        _Resp(payload=_gemini_text("not json")),
        _Resp(payload=_gemini_text("still not json")),
    ]
    calls = []

    def fake_post(*a, **k):
        calls.append(1)
        return responses.pop(0)

    monkeypatch.setattr("app.services.ai.gemini.requests.post", fake_post)

    provider = GeminiProvider("key")
    result = provider.triage(_msg())

    from app.services.ai.mock import MockProvider

    assert len(calls) == 2  # exactly one retry
    assert result == MockProvider().triage(_msg())


def test_retry_can_recover_valid_json(monkeypatch):
    responses = [
        _Resp(payload=_gemini_text("not json")),
        _Resp(payload=_gemini_text({
            "category": 2, "confidence": 0.8, "summary": "Receipt",
            "asks": [], "deadline": None,
        })),
    ]
    monkeypatch.setattr(
        "app.services.ai.gemini.requests.post", lambda *a, **k: responses.pop(0)
    )

    result = GeminiProvider("key").triage(_msg())
    assert result["category"] == 2
    assert result["confidence"] == 0.8


def test_mock_triage_system_email_is_fyi_not_needs_reply():
    from app.services.ai.mock import MockProvider

    provider = MockProvider()
    msgs = [
        {
            "subject": "Upcoming changes to Google Play purchase verification",
            "from_name": "Google Play",
            "from_email": "googleplay-noreply@google.com",
            "snippet": "Hello, In the coming weeks, we're making changes that will affect purchase verification settings.",
        },
        {
            "subject": "A new sign-in on Windows proworkingpurpose@gmail.com",
            "from_name": "Google",
            "from_email": "no-reply@accounts.google.com",
            "snippet": "We noticed a new sign-in to your Google Account on a Windows device.",
        },
        {
            "subject": "Account recovered successfully proworkingpurpose@gmail.com",
            "from_name": "Google",
            "from_email": "no-reply@google.com",
            "snippet": "Welcome back to your account.",
        },
    ]
    for m in msgs:
        result = provider.triage(m)
        assert result["category"] == 2, f"Expected FYI for {m['from_email']}, got {result['category']}: {m['subject']}"


def test_mock_triage_urgent_keywords():
    from app.services.ai.mock import MockProvider

    provider = MockProvider()
    cases = [
        ("Maya needs the signed renewal by Friday", "renewal", 0),
        ("Q3 contract renewal - signed copy needed", "signed", 0),
        ("Urgent: deadline is today", "deadline", 0),
        ("Overdue payment - action required", "overdue", 0),
    ]
    for text, kw, expected in cases:
        result = provider.triage({"subject": text, "from_name": "X", "from_email": "x@y.com", "snippet": ""})
        assert result["category"] == expected, f"Expected urgent({expected}) for '{text}', got {result['category']}"


def test_mock_triage_newsletter_and_low():
    from app.services.ai.mock import MockProvider

    provider = MockProvider()
    assert provider.triage({
        "subject": "Ten launches you missed", "from_name": "Product Weekly",
        "from_email": "newsletter@productweekly.com", "snippet": "Newsletter digest.",
    })["category"] == 3
    assert provider.triage({
        "subject": "Friday lunch poll", "from_name": "Office Admin",
        "from_email": "admin@office.com", "snippet": "Tacos, ramen or salad?",
    })["category"] == 4


def test_mock_triage_needs_reply_and_default():
    from app.services.ai.mock import MockProvider

    provider = MockProvider()
    # Question → needs reply
    assert provider.triage({
        "subject": "Can you reply to this?", "from_name": "Praveen",
        "from_email": "praveen@example.com", "snippet": "Can you reply to this?",
    })["category"] == 1
    # Nothing matches → default needs_reply (never low)
    assert provider.triage({
        "subject": "Hello there", "from_name": "X", "from_email": "x@y.com", "snippet": "just saying hi",
    })["category"] == 1


def test_extract_tasks_parses_list_and_clamps(monkeypatch):
    monkeypatch.setattr(
        "app.services.ai.gemini.requests.post",
        lambda *a, **k: _Resp(payload=_gemini_text([
            {"title": "Send contract", "due_at": "2027-01-05", "confidence": 0.9},
            {"title": "", "confidence": 0.3},
            {"title": "Call Maya", "due_at": None, "confidence": 1.7},
        ])),
    )
    tasks = GeminiProvider("key").extract_tasks(_msg())
    assert [t["title"] for t in tasks] == ["Send contract", "Call Maya"]
    assert tasks[1]["confidence"] == 1.0


def test_draft_falls_back_when_call_fails(monkeypatch):
    monkeypatch.setattr(
        "app.services.ai.gemini.requests.post",
        lambda *a, **k: _Resp(status_code=500, payload={}),
    )
    thread = {"subject": "Hello", "from_name": "Maya", "from_email": "m@x.com"}
    result = GeminiProvider("key").draft(thread, "formal", {"user_name": "Kothaa"})
    body = result["draft"] if isinstance(result, dict) else result
    assert body.startswith("Dear Maya,")
    assert "Hello" in body
    assert body.rstrip().endswith("Kothaa")
    assert "Sam" not in body


def test_mock_draft_uses_user_name_for_every_style():
    from app.services.ai.mock import MockProvider

    provider = MockProvider()
    thread = {"subject": "Hello", "from_name": "Maya"}
    default = provider.draft(thread, "default", {"user_name": "Kothaa"})
    short = provider.draft(thread, "short", {"user_name": "Kothaa"})
    formal = provider.draft(thread, "formal", {"user_name": "Kothaa"})

    def _body(r):
        return r["draft"] if isinstance(r, dict) else r

    assert _body(default).rstrip().endswith("Thanks,\nKothaa")
    assert _body(short).rstrip().endswith("Kothaa")
    assert _body(formal).rstrip().endswith("Kind regards,\nKothaa")
    assert all("Sam" not in _body(b) for b in (default, short, formal))


def test_mock_draft_without_name_does_not_invent_one():
    from app.services.ai.mock import MockProvider

    result = MockProvider().draft(
        {"subject": "Hello", "from_name": "Maya"}, "default", {}
    )
    body = result["draft"] if isinstance(result, dict) else result
    assert body.rstrip().endswith("Thanks,")
    assert "Sam" not in body


def test_mock_short_draft_is_genuinely_short_and_natural():
    from app.services.ai.mock import MockProvider

    provider = MockProvider()
    thread = {"subject": "Easy self-care you can start today", "from_name": "Reader"}
    short = provider.draft(thread, "short", {"user_name": "Kothaa"})
    default = provider.draft(thread, "default", {"user_name": "Kothaa"})

    def _body(r):
        return r["draft"] if isinstance(r, dict) else r

    # Short is meaningfully shorter than default.
    assert len(_body(short)) < len(_body(default))
    # Natural, simple sign-off with the user's name.
    assert _body(short).rstrip().endswith("Kothaa")
    assert "get back to you shortly" not in _body(short)
    assert "Sam" not in _body(short)


def test_mock_regenerate_cycles_through_styles():
    from app.services.ai.mock import MockProvider

    provider = MockProvider()
    thread = {"subject": "Hello", "from_name": "Maya"}
    styles = ["default", "short", "formal", "default"]
    bodies = [provider.draft(thread, s, {"user_name": "Kothaa"}) for s in styles]

    def _body(r):
        return r["draft"] if isinstance(r, dict) else r

    # Cycling returns to default content after formal.
    assert _body(bodies[0]) == _body(bodies[3])
    # Each style is distinct.
    assert _body(bodies[0]) != _body(bodies[1]) != _body(bodies[2])
    assert all("Sam" not in _body(b) for b in bodies)


def test_factory_selects_gemini(monkeypatch):
    import app.services.ai as ai

    monkeypatch.setattr(ai, "_PROVIDER", None)
    monkeypatch.setenv("AI_PROVIDER", "gemini")
    monkeypatch.setenv("GEMINI_API_KEY", "abc123")
    monkeypatch.setenv("GEMINI_MODEL", "gemini-2.5-flash")

    provider = ai.get_provider()
    assert isinstance(provider, ai.GeminiProvider)
    assert provider.api_key == "abc123"
    assert provider.model == "gemini-2.5-flash"
    monkeypatch.setattr(ai, "_PROVIDER", None)


def test_budget_exhaustion_falls_back_to_mock(monkeypatch, caplog):
    from app.services.ai.budget import used_today
    from app.services.ai.mock import MockProvider

    calls = []

    def fake_post(*a, **k):
        calls.append(1)
        return _Resp(payload=_gemini_text({
            "category": 2, "confidence": 0.8, "summary": "ok",
            "asks": [], "deadline": None,
        }))

    monkeypatch.setattr("app.services.ai.gemini.requests.post", fake_post)
    monkeypatch.setenv("GEMINI_DAILY_BUDGET", "2")

    provider = GeminiProvider("key")
    provider.triage(_msg())
    provider.triage(_msg())

    with caplog.at_level(logging.WARNING):
        result = provider.triage(_msg())

    assert len(calls) == 2  # third call never left the machine
    assert provider.last_error == "budget"
    assert result == MockProvider().triage(_msg())
    assert "budget reached, using mock" in caplog.text.lower()
    assert used_today() == 2


def test_triage_cache_prevents_second_call(app, monkeypatch):
    from app.extensions import db

    calls = []

    def fake_post(*a, **k):
        calls.append(1)
        return _Resp(payload=_gemini_text({
            "category": 0, "confidence": 0.9, "summary": "Sign it",
            "asks": ["sign"], "deadline": "Friday",
        }))

    monkeypatch.setattr("app.services.ai.gemini.requests.post", fake_post)

    provider = GeminiProvider("key")
    message = _msg(id="message-cache-1")

    with app.app_context():
        first = provider.triage(message)
        db.session.commit()  # persist the cache row
        second = provider.triage(message)

    assert len(calls) == 1
    assert first == second
    assert first["category"] == 0
