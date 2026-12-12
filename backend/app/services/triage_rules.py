"""Deterministic triage rules — run before any AI call to save Gemini quota.

Rules are ordered; the first matching rule decides the lane and returns
``(category, confidence, source="rule", extra)``. Extra is a dict of
additional fields (sender_type, needs_reply, reason, key_facts).

Prompt 5 additions:
- Learned rules from user corrections (checked before all other rules)
- Sender importance from SenderStats (important senders never below lane 1)
- needs_review flag when uncertainty is high
"""
from __future__ import annotations

import re

# Promotional keywords that push bulk mail to lane 4 instead of 3.
PROMO_KEYWORDS = [
    "sale", "discount", "offer", "promo", "cashback", "limited time",
    "act now", "buy now", "shop", "deal", "% off", "free shipping",
]

# Transactional automated mail that is FYI (lane 2) even when automated.
TRANSACTIONAL_KEYWORDS = [
    "receipt", "invoice", "order", "shipping", "delivered", "payout",
    "verification", "otp", "one-time", "login", "sign-in", "account",
    "payment", "transaction", "statement", "balance",
]


def _text(msg: dict) -> str:
    return " ".join(
        str(msg.get(k, "")) for k in ("subject", "snippet", "body", "clean_body")
    ).lower()


def _sender_domain(msg: dict) -> str:
    email = (msg.get("from_email") or "").lower()
    return email.split("@")[-1] if "@" in email else ""


def _is_noreply(msg: dict) -> bool:
    sender = f"{msg.get('from_name','')} {msg.get('from_email','')}".lower()
    return bool(msg.get("noreply_sender")) or any(
        s in sender for s in ("no-reply@", "noreply@", "no_reply@", "accounts.google.com", "mailer@")
    )


def _vip_senders(user_profile: dict | None) -> set[str]:
    if not user_profile:
        return set()
    kp = user_profile.get("knowledge_profile")
    if isinstance(kp, str):
        import json
        try:
            kp = json.loads(kp)
        except Exception:
            kp = {}
    if not isinstance(kp, dict):
        return set()
    vips = kp.get("vip_senders") or []
    return {str(v).lower() for v in vips}


def _never_urgent(user_profile: dict | None) -> set[str]:
    if not user_profile:
        return set()
    kp = user_profile.get("knowledge_profile")
    if isinstance(kp, str):
        import json
        try:
            kp = json.loads(kp)
        except Exception:
            kp = {}
    if not isinstance(kp, dict):
        return set()
    nu = kp.get("never_urgent") or []
    return {str(v).lower() for v in nu}


def triage_rules(msg: dict, user_profile: dict | None = None) -> dict | None:
    """Return a triage result dict if a deterministic rule matches, else None.

    Result keys: category, confidence, source, sender_type, needs_reply,
    reason, key_facts, needs_review (optional).
    """
    text = _text(msg)
    domain = _sender_domain(msg)
    signals = msg.get("signals") or {}
    list_unsubscribe = bool(signals.get("list_unsubscribe"))
    precedence_bulk = bool(signals.get("precedence_bulk"))
    auto_submitted = bool(signals.get("auto_submitted"))
    has_calendar_invite = bool(signals.get("has_calendar_invite"))
    user_in_to = bool(msg.get("user_in_to", True))
    user_sent_last = bool(msg.get("user_sent_last"))
    user_replied_before = bool(msg.get("user_replied_before"))

    vips = _vip_senders(user_profile)
    never_urgent = _never_urgent(user_profile)

    sender_importance = float(msg.get("sender_importance") or 0.0)
    learned_rule = msg.get("learned_rule")  # LearnedRule object or None

    # --- Rule 0: learned rule from user corrections (highest priority) ---
    if learned_rule is not None and learned_rule.confirmed:
        return {
            "category": int(learned_rule.lane),
            "confidence": 0.95,
            "source": "rule",
            "sender_type": "person",
            "needs_reply": int(learned_rule.lane) == 1,
            "reason": f"learned rule: {learned_rule.reason or 'user correction'}",
            "key_facts": [],
            "needs_review": False,
        }

    # --- Rule 1: automated or bulk ---
    if list_unsubscribe or precedence_bulk:
        is_promo = any(kw in text for kw in PROMO_KEYWORDS)
        category = 4 if is_promo else 3
        sender_type = "marketing"
        # Important sender overrides bulk -> needs_reply at minimum
        if sender_importance >= 0.5 and category in (3, 4):
            category = 1
            sender_type = "person"
            return {
                "category": category,
                "confidence": 0.85,
                "source": "rule",
                "sender_type": sender_type,
                "needs_reply": True,
                "reason": "bulk mail from important sender",
                "key_facts": [],
                "needs_review": False,
            }
        return {
            "category": category,
            "confidence": 0.9,
            "source": "rule",
            "sender_type": sender_type,
            "needs_reply": False,
            "reason": "bulk or marketing mail",
            "key_facts": [],
            "needs_review": False,
        }

    # --- Rule 2: transactional automated mail -> FYI (lane 2) ---
    if auto_submitted or _is_noreply(msg):
        is_transactional = any(kw in text for kw in TRANSACTIONAL_KEYWORDS)
        if is_transactional:
            return {
                "category": 2,
                "confidence": 0.85,
                "source": "rule",
                "sender_type": "automated",
                "needs_reply": False,
                "reason": "transactional notification",
                "key_facts": [],
                "needs_review": False,
            }
        return {
            "category": 2,
            "confidence": 0.8,
            "source": "rule",
            "sender_type": "automated",
            "needs_reply": False,
            "reason": "automated system mail",
            "key_facts": [],
            "needs_review": False,
        }

    # --- Rule 3: calendar invite ---
    if has_calendar_invite:
        meeting_soon = any(kw in text for kw in ("tomorrow", "today", "within 24 hours"))
        category = 0 if meeting_soon else 1
        if never_urgent and domain in never_urgent:
            category = 1
        return {
            "category": category,
            "confidence": 0.8,
            "source": "rule",
            "sender_type": "business",
            "needs_reply": True,
            "reason": "calendar invite needs RSVP",
            "key_facts": [],
            "needs_review": False,
        }

    # --- Rule 4: urgent keywords with action need ---
    urgent_kw = [
        "deadline", "today", "asap", "urgent", "renewal", "signed", "by friday",
        "overdue", "critical", "emergency", "action required", "payment failed",
        "payment of", "update your card", "account takeover",
    ]
    if any(kw in text for kw in urgent_kw):
        if not (list_unsubscribe or precedence_bulk):
            category = 0
            if never_urgent and domain in never_urgent:
                category = 1
            return {
                "category": category,
                "confidence": 0.85,
                "source": "rule",
                "sender_type": "business",
                "needs_reply": bool("?" in text or "can you" in text or "could you" in text),
                "reason": "deadline or action needed",
                "key_facts": [],
                "needs_review": False,
            }

    # --- Rule 5: direct question / request from a person ---
    needs_reply_kw = [
        "?", "can you", "could you", "please confirm", "available",
        "please reply", "respond", "thoughts", "input", "feedback",
    ]
    if any(kw in text for kw in needs_reply_kw) and user_in_to:
        category = 1
        if never_urgent and domain in never_urgent:
            category = 1
        # Important sender: never below lane 1
        if sender_importance >= 0.5:
            category = max(category, 1)
        return {
            "category": category,
            "confidence": 0.75,
            "source": "rule",
            "sender_type": "person",
            "needs_reply": True,
            "reason": "direct question to you",
            "key_facts": [],
            "needs_review": False,
        }

    # --- Rule 6: CC only, no question -> FYI ---
    if not user_in_to and not any(kw in text for kw in needs_reply_kw):
        # Important sender: never below lane 1 even if CC only
        if sender_importance >= 0.5:
            return {
                "category": 1,
                "confidence": 0.75,
                "source": "rule",
                "sender_type": "person",
                "needs_reply": True,
                "reason": "important sender CC'd",
                "key_facts": [],
                "needs_review": False,
            }
        return {
            "category": 2,
            "confidence": 0.7,
            "source": "rule",
            "sender_type": "person",
            "needs_reply": False,
            "reason": "cc only, no question",
            "key_facts": [],
            "needs_review": False,
        }

    # --- Rule 7: user sent last, no answer -> FYI unless deadline near ---
    if user_sent_last and not user_replied_before:
        if any(kw in text for kw in urgent_kw):
            category = 0 if not (never_urgent and domain in never_urgent) else 1
            if sender_importance >= 0.5:
                category = max(category, 1)
            return {
                "category": category,
                "confidence": 0.7,
                "source": "rule",
                "sender_type": "person",
                "needs_reply": False,
                "reason": "you wrote last, deadline near",
                "key_facts": [],
                "needs_review": False,
            }
        return {
            "category": 2,
            "confidence": 0.7,
            "source": "rule",
            "sender_type": "person",
            "needs_reply": False,
            "reason": "you wrote last, no answer yet",
            "key_facts": [],
            "needs_review": False,
        }

    return None
