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

# ─────────────────────────────────────────────────────────────────────────────
# Promotional keywords → Newsletter (lane 4) or Low priority (lane 3)
# ─────────────────────────────────────────────────────────────────────────────
PROMO_KEYWORDS = [
    # sales / discounts
    "sale", "discount", "offer", "promo", "promotion", "cashback", "limited time",
    "act now", "buy now", "shop", "deal", "% off", "free shipping", "free delivery",
    "clearance", "bundle", "special offer", "exclusive offer", "limited offer",
    "flash sale", "black friday", "cyber monday", "seasonal", "holiday sale",
    "new arrival", "back in stock", "restock", "pre-order", "early access",
    "vip access", "member exclusive", "loyalty", "reward", "points", "coupon",
    "promo code", "promo code", "referral", "refer a friend", "gift card",
    "gift voucher", "gift certificate",
    # newsletters / marketing
    "newsletter", "weekly digest", "monthly digest", "roundup", "this week",
    "this month", "this year", "top stories", "top picks", "editor's pick",
    "curated", "handpicked", "featured", "highlight", "spotlight",
    "insider", "inside scoop", "behind the scenes", "sneak peek", "preview",
    "launch", "new launch", "coming soon", "announcement", "press release",
    "media kit", "brand update", "company news", "product update",
    "feature update", "feature release", "what's new", "what's new this week",
    "trending", "viral", "must read", "must watch", "must see",
    "you might like", "you may like", "recommended for you",
    "picked for you", "just for you", "exclusively for you",
    # unsubscribe / bulk signals
    "unsubscribe", "manage preferences", "update preferences", "opt-out",
    "opt out", "email preferences", "communication preferences",
]

# ─────────────────────────────────────────────────────────────────────────────
# Transactional automated mail → FYI (lane 2)
# ─────────────────────────────────────────────────────────────────────────────
TRANSACTIONAL_KEYWORDS = [
    # receipts / invoices / payments
    "receipt", "invoice", "order", "shipping", "delivered", "delivery",
    "shipment", "tracking", "track order", "order confirmation", "order #",
    "order number", "payout", "payout confirmation", "verification",
    "verification code", "otp", "one-time password", "login", "sign-in",
    "sign in", "sign-in", "log-in", "log in", "account", "account update",
    "account security", "account verification", "payment", "payment received",
    "payment confirmation", "transaction", "transaction receipt",
    "statement", "balance", "balance alert", "low balance", "credit",
    "debit", "refund", "refund processed", "refund issued",
    "subscription", "subscription confirmation", "renewal", "renewal notice",
    "auto-renew", "auto renew", "billing", "invoice due", "payment due",
    "failed payment", "payment failed", "card declined", "card expired",
    "update your card", "update payment method", "add payment method",
    # alerts / notifications
    "alert", "alert: ", "notification", "notification:", "notify",
    "notification from", "security alert", "security notice", "login alert",
    "login notification", "new login", "sign-in alert", "password reset",
    "password change", "reset your password", "forgot password",
    "account recovery", "two-factor", "2fa", "two step verification",
    # calendar / scheduling
    "calendar", "calendar invite", "calendar invitation", "meeting invite",
    "meeting invitation", "meeting request", "event invite", "event invitation",
    "rsvp", "rsvp now", "accept invite", "decline invite",
    # system / service
    "system notification", "system alert", "service update",
    "service notification", "maintenance", "maintenance window",
    "downtime", "maintenance notice", "service notice",
    "welcome", "welcome aboard", "welcome to", "getting started",
    "get started", "setup", "set up", "onboarding", "tutorial",
    "how to", "help center", "help desk", "support ticket",
    "ticket #", "ticket number", "case #", "case number",
]

# ─────────────────────────────────────────────────────────────────────────────
# Urgent keywords → Urgent (lane 0)
# ─────────────────────────────────────────────────────────────────────────────
URGENT_KEYWORDS = [
    # time / deadline
    "deadline", "today", "asap", "urgent", "urgently", "immediately",
    "right now", "right away", "right now", "instant", "instantly",
    "emergency", "critical", "critical issue", "critical alert",
    "action required", "action needed", "action item", "action needed",
    "renewal", "renewal notice", "renew by", "expire", "expires",
    "expiring soon", "expires today", "expires tomorrow", "by friday",
    "by monday", "by tuesday", "by wednesday", "by thursday",
    "this week", "end of week", "end of day", "eod", "cob",
    "overdue", "past due", "late", "delayed", "missed deadline",
    "missed payment", "payment failed", "payment overdue",
    # security / account
    "account takeover", "account compromised", "security breach",
    "unauthorized access", "suspicious activity", "unusual activity",
    "unusual sign-in", "unusual login", "new device", "new login",
    "security alert", "security warning", "security notice",
    # money / business critical
    "payment failed", "payment of", "update your card",
    "card declined", "card expired", "billing issue",
    "invoice overdue", "outstanding balance", "balance due",
    "amount due", "pay now", "settle", "settle now",
    # legal / compliance
    "legal notice", "legal action", "lawsuit", "court",
    "subpoena", "compliance", "regulatory", "audit",
    # general urgency markers
    "immediate attention", "immediate action", "immediate response",
    "respond immediately", "reply immediately", "call now",
    "call asap", "call urgent", "contact now", "contact us now",
    "time sensitive", "time-critical", "high priority", "top priority",
    "priority urgent", "flag urgent", "flag important",
]

# ─────────────────────────────────────────────────────────────────────────────
# Direct question / request → Needs reply (lane 1)
# ─────────────────────────────────────────────────────────────────────────────
NEEDS_REPLY_KEYWORDS = [
    # question words
    "?", "can you", "could you", "would you", "will you",
    "do you", "did you", "are you", "is it", "are there",
    "have you", "has anyone", "anyone know", "anyone recommend",
    # please / request
    "please confirm", "please reply", "please respond",
    "please let me know", "please advise", "please send",
    "please share", "please provide", "please send me",
    "please send me the", "please send the", "send me",
    "send us", "send to me", "send to us",
    "respond", "response", "reply", "replies",
    "thoughts", "input", "feedback", "comments",
    "your thoughts", "your input", "your feedback",
    "what do you think", "what are your thoughts",
    "let me know", "let us know", "keep me posted",
    "keep us posted", "keep in touch", "get back to me",
    "get back to us", "get back to you",
    "hear from you", "hear from us", "look forward to hearing",
    "looking forward to hearing", "awaiting your reply",
    "awaiting response", "waiting for your reply",
    "waiting to hear from you", "hear back from you",
    "hear back from us", "get back to me soon",
    "as soon as possible", "at your earliest convenience",
    "when you get a chance", "when you have a moment",
    "when you're available", "when available",
    # scheduling / meeting
    "meet", "meeting", "meet up", "catch up",
    "available", "availability", "free time",
    "does this work", "does that work", "work for you",
    "work for us", "works for you", "works for us",
    "suggest a time", "suggest times", "propose a time",
    "what time", "what day", "which day", "which time",
    "schedule", "scheduling", "reschedule", "reschedule meeting",
    "move meeting", "change meeting", "change time",
    "calendar", "calendar invite", "calendar invitation",
    "rsvp", "rsvp now", "accept invite", "decline invite",
    # action / task
    "task", "tasks", "to-do", "todo", "action item",
    "action items", "follow up", "follow-up", "follow up on",
    "follow up with", "check in", "check in on",
    "look into", "look into this", "investigate",
    "resolve", "resolve this", "fix", "fix this",
    "help", "help me", "help us", "assist",
    "assist me", "assist us", "support",
    # approval / decision
    "approve", "approval", "approved", "approve this",
    "sign off", "sign-off", "sign off on",
    "decide", "decision", "make a decision",
    "choose", "select", "pick one", "pick",
    "vote", "voting", "poll", "polling",
    # confirmation
    "confirm", "confirmation", "confirmed",
    "verify", "verify this", "validate",
    "acknowledge", "acknowledgement", "acknowledge receipt",
    "received", "received this", "got this",
]

# ─────────────────────────────────────────────────────────────────────────────
# FYI → FYI (lane 2) — informational, no action needed
# ─────────────────────────────────────────────────────────────────────────────
FYI_KEYWORDS = [
    # information / updates
    "fyi", "for your information", "for your info",
    "just letting you know", "letting you know",
    "heads up", "give you a heads up",
    "wanted to share", "sharing with you",
    "sharing this with you", "passing along",
    "passing this along", "forwarded", "forward",
    "fwd:", "fw:", "re:", "regarding",
    "about", "concerning", "regarding", "re",
    "update", "update on", "update regarding",
    "status update", "progress update", "project update",
    "team update", "company update", "product update",
    "feature update", "release note", "release notes",
    "changelog", "what's changed", "what changed",
    "new feature", "new features", "new functionality",
    "improvement", "improvements", "enhancement",
    "bug fix", "bug fixes", "fixes", "resolved",
    "resolved issue", "fixed issue", "fixed",
    "announcement", "announcements", "notice",
    "notice:", "bulletin", "memo", "memorandum",
    "dear team", "dear all", "hello team",
    "hello everyone", "hi team", "hi everyone",
    "good morning", "good afternoon", "good evening",
    # news / media
    "news", "newsletter", "news update", "daily news",
    "weekly news", "monthly news", "breaking news",
    "top story", "top stories", "headline",
    "article", "read more", "read the full article",
    "read the full story", "read full story",
    # reports / data
    "report", "reporting", "analytics", "analytics report",
    "metrics", "dashboard", "dashboard report",
    "insights", "insight", "key insights",
    "summary", "summarize", "summary report",
    "executive summary", "weekly summary",
    "monthly summary", "quarterly summary",
    # general info
    "info", "information", "information about",
    "details", "detail", "more details",
    "full details", "full details here",
    "overview", "overview of", "overview of this",
    "introduction", "introducing", "introducing new",
    "meet", "meet our", "meet the team",
    "welcome", "welcome aboard", "welcome to",
    "getting started", "get started",
    "how to", "how-to", "tutorial", "guide",
    "user guide", "user manual", "documentation",
    "help center", "help article", "kb article",
    "faq", "frequently asked questions",
    "tips", "tip", "tip of the day",
    "best practice", "best practices",
    "learn more", "learn more here",
    "discover", "explore", "explore more",
]

# ─────────────────────────────────────────────────────────────────────────────
# Newsletter → Newsletter (lane 4)
# ─────────────────────────────────────────────────────────────────────────────
NEWSLETTER_KEYWORDS = [
    # sales / discounts
    "sale", "discount", "offer", "promo", "promotion", "cashback", "limited time",
    "act now", "buy now", "shop", "deal", "% off", "free shipping",
    "free delivery", "clearance", "bundle", "special offer", "exclusive offer",
    "limited offer", "flash sale", "black friday", "cyber monday",
    "seasonal", "holiday sale", "new arrival", "back in stock",
    "restock", "pre-order", "early access", "vip access",
    "member exclusive", "loyalty", "reward", "points", "coupon",
    "promo code", "promo code", "referral", "refer a friend",
    "gift card", "gift voucher", "gift certificate",
    # newsletters / digests
    "newsletter", "weekly digest", "monthly digest", "roundup",
    "this week", "this month", "this year", "top stories",
    "top picks", "editor's pick", "curated", "handpicked",
    "featured", "highlight", "spotlight", "insider",
    "inside scoop", "behind the scenes", "sneak peek", "preview",
    "launch", "new launch", "coming soon", "announcement",
    "press release", "media kit", "brand update",
    "company news", "product update", "feature update",
    "feature release", "what's new", "what's new this week",
    "trending", "viral", "must read", "must watch",
    "must see", "you might like", "you may like",
    "recommended for you", "picked for you",
    "just for you", "exclusively for you",
    # unsubscribe / bulk signals
    "unsubscribe", "manage preferences", "update preferences",
    "opt-out", "opt out", "email preferences",
    "communication preferences",
]

# ─────────────────────────────────────────────────────────────────────────────
# Low priority → Low priority (lane 3)
# ─────────────────────────────────────────────────────────────────────────────
LOW_PRIORITY_KEYWORDS = [
    # general FYI / informational
    "fyi", "for your information", "just letting you know",
    "letting you know", "heads up", "wanted to share",
    "sharing with you", "sharing this with you",
    "passing along", "passing this along", "forwarded",
    "forward", "fwd:", "fw:", "re:", "regarding",
    # news / media
    "news", "news update", "daily news", "weekly news",
    "monthly news", "breaking news", "top story",
    "top stories", "headline", "article", "read more",
    "read the full article", "read the full story",
    "read full story", "newsletter", "weekly digest",
    # reports / data
    "report", "reporting", "analytics", "analytics report",
    "metrics", "dashboard", "dashboard report",
    "insights", "insight", "key insights",
    "summary", "summarize", "summary report",
    "executive summary", "weekly summary",
    "monthly summary", "quarterly summary",
    # general info
    "info", "information", "information about",
    "details", "detail", "more details",
    "full details", "full details here",
    "overview", "overview of", "overview of this",
    "introduction", "introducing", "introducing new",
    "welcome", "welcome aboard", "welcome to",
    "getting started", "get started",
    "how to", "how-to", "tutorial", "guide",
    "user guide", "user manual", "documentation",
    "help center", "help article", "kb article",
    "faq", "frequently asked questions",
    "tips", "tip", "tip of the day",
    "best practice", "best practices",
    "learn more", "learn more here",
    "discover", "explore", "explore more",
    # social / personal
    "happy birthday", "birthday", "congratulations",
    "congrats", "thank you", "thanks", "thankyou",
    "appreciate", "appreciation", "grateful",
    "merry christmas", "happy holidays",
    "happy new year", "happy diwali", "happy eid",
    "season's greetings", "season greetings",
    "warm regards", "best regards", "kind regards",
    "sincerely", "yours sincerely", "cheers",
    # casual / social
    "hi", "hello", "hey", "hey there",
    "good morning", "good afternoon", "good evening",
    "hope you're well", "hope all is well",
    "hope you are well", "hope everything is well",
    "how are you", "how's it going", "what's up",
    "long time no see", "nice to meet you",
    "nice to e-meet", "great to meet you",
    "great to connect", "nice connecting",
    # general social / casual
    "lunch", "coffee", "coffee chat", "catch up",
    "catching up", "reconnect", "reconnecting",
    "network", "networking", "introduction",
    "intro", "introduce", "introduce you to",
    "referral", "refer", "recommend",
    "recommendation", "endorsement", "testimonial",
    # events / invites (non-urgent)
    "event", "webinar", "workshop", "seminar",
    "conference", "meetup", "meet-up",
    "happy hour", "party", "celebration",
    "celebrate", "celebration invite", "party invite",
    "save the date", "mark your calendar",
    "block your calendar", "block time",
    # general / misc
    "misc", "miscellaneous", "general", "general info",
    "general information", "general update",
    "general announcement", "general notice",
    "fyi:", "info:", "information:", "notice:",
    "announcement:", "update:", "news:", "newsletter:",
]

print("triage_rules loaded — keyword counts:")
print(f"  PROMO_KEYWORDS: {len(PROMO_KEYWORDS)}")
print(f"  TRANSACTIONAL_KEYWORDS: {len(TRANSACTIONAL_KEYWORDS)}")
print(f"  URGENT_KEYWORDS: {len(URGENT_KEYWORDS)}")
print(f"  NEEDS_REPLY_KEYWORDS: {len(NEEDS_REPLY_KEYWORDS)}")
print(f"  FYI_KEYWORDS: {len(FYI_KEYWORDS)}")
print(f"  NEWSLETTER_KEYWORDS: {len(NEWSLETTER_KEYWORDS)}")
print(f"  LOW_PRIORITY_KEYWORDS: {len(LOW_PRIORITY_KEYWORDS)}")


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
    if any(kw in text for kw in URGENT_KEYWORDS):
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
    if any(kw in text for kw in NEEDS_REPLY_KEYWORDS) and user_in_to:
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
    if not user_in_to and not any(kw in text for kw in NEEDS_REPLY_KEYWORDS):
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
        if any(kw in text for kw in URGENT_KEYWORDS):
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
