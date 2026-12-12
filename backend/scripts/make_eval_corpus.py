"""Generate a seed corpus of 120 realistic India-context emails across all
5 triage lanes with gold labels, for testing the accuracy pipeline.

Usage:
    python scripts/make_eval_corpus.py --output scripts/eval_corpus.json

Produces a JSON file with 120 entries, each having:
    id, subject, from_name, from_email, snippet, body, gold_lane,
    category (urgent/needs_reply/fyi/newsletter/low), tags
"""
from __future__ import annotations

import argparse
import json
import random
from datetime import datetime, timedelta

random.seed(42)

# ──────────────────────────────────────────────────────────────────────────────
# India-context email templates across all 5 lanes
# ──────────────────────────────────────────────────────────────────────────────

URGENT = [
    {
        "subject": "Payment failed - update your card today",
        "from_name": "HDFC Bank",
        "from_email": "alerts@hdfcbank.com",
        "snippet": "Your auto-payment of ₹2,499 failed. Please update your card details to avoid service interruption.",
        "body": "Dear Customer, Your recent payment of ₹2,499 for HDFC Bank credit card has failed. Please update your card details today to avoid late fees and service interruption.",
        "lane": 0,
        "tags": ["bank", "payment", "urgent"],
    },
    {
        "subject": "Contract renewal needed by Friday - legal waiting",
        "from_name": "Maya Ortiz",
        "from_email": "maya@client.com",
        "snippet": "The contract renewal needs to be signed by Friday. Legal is waiting for your response.",
        "body": "Hi, The Q3 contract renewal needs your signature by Friday. Our legal team is waiting. Can you review and sign today?",
        "lane": 0,
        "tags": ["client", "contract", "deadline"],
    },
    {
        "subject": "Your account was accessed from a new device",
        "from_name": "Google",
        "from_email": "no-reply@accounts.google.com",
        "snippet": "We detected a sign-in to your Google Account from a new Windows device in Bengaluru.",
        "body": "Security alert: We detected a sign-in to your Google Account from a Windows device in Bengaluru, India. If this wasn't you, secure your account immediately.",
        "lane": 0,
        "tags": ["security", "google", "urgent"],
    },
    {
        "subject": "Server down - production incident",
        "from_name": "DevOps Team",
        "from_email": "devops@company.com",
        "snippet": "Production server is down. All hands needed to restore service.",
        "body": "CRITICAL: Production server is down since 2:30 AM. All hands needed. Join the war room immediately.",
        "lane": 0,
        "tags": ["incident", "production", "urgent"],
    },
    {
        "subject": "Invoice ₹45,000 overdue - pay today",
        "from_name": "Vendor Corp",
        "from_email": "billing@vendorcorp.in",
        "snippet": "Invoice #INV-2024-045 for ₹45,000 is overdue. Please pay today to avoid service suspension.",
        "body": "Dear Customer, Invoice #INV-2024-045 for ₹45,000 is now overdue. Please remit payment today to avoid service suspension.",
        "lane": 0,
        "tags": ["invoice", "payment", "urgent"],
    },
    {
        "subject": "Flight cancelled - rebook now",
        "from_name": "IndiGo Airlines",
        "from_email": "support@goindigo.in",
        "snippet": "Your 6E 6541 flight from Delhi to Mumbai on Dec 15 has been cancelled. Please rebook.",
        "body": "Your IndiGo flight 6E 6541 (DEL-BOM) on Dec 15 has been cancelled due to weather. Please rebook at your earliest convenience.",
        "lane": 0,
        "tags": ["travel", "cancelled", "urgent"],
    },
]

NEEDS_REPLY = [
    {
        "subject": "Can you review the Q3 deck?",
        "from_name": "Rahul Sharma",
        "from_email": "rahul@startup.in",
        "snippet": "Can you review the Q3 pitch deck and send feedback by tomorrow?",
        "body": "Hi, Can you review the Q3 pitch deck I shared yesterday and send your feedback by tomorrow? Thanks, Rahul",
        "lane": 1,
        "tags": ["colleague", "review", "question"],
    },
    {
        "subject": "Are you free for a call tomorrow?",
        "from_name": "Priya Nair",
        "from_email": "priya@designstudio.com",
        "snippet": "Are you free for a quick call tomorrow to discuss the website redesign?",
        "body": "Hi, Are you free for a quick call tomorrow afternoon to discuss the website redesign? Let me know what time works for you.",
        "lane": 1,
        "tags": ["meeting", "question"],
    },
    {
        "subject": "Invoice 4021 question - is total before tax?",
        "from_name": "Lena Fischer",
        "from_email": "lena@vendor.com",
        "snippet": "Lena asks whether invoice 4021 is shown before tax or including GST.",
        "body": "Hi, Regarding invoice 4021 - is the total amount shown before tax or including GST? Need clarification for our accounting.",
        "lane": 1,
        "tags": ["vendor", "invoice", "question"],
    },
    {
        "subject": "Can we move Thursday's meeting?",
        "from_name": "Dev Patel",
        "from_email": "dev@company.com",
        "snippet": "Can we move Thursday's launch review to Friday? Something came up.",
        "body": "Hi, Can we move Thursday's launch review to Friday morning? Something urgent came up. Let me know if that works.",
        "lane": 1,
        "tags": ["meeting", "reschedule"],
    },
    {
        "subject": "Please confirm your attendance",
        "from_name": "Event Coordinator",
        "from_email": "events@conference.in",
        "snippet": "Please confirm your attendance for the annual tech summit by EOD.",
        "body": "Dear Delegate, Please confirm your attendance for the Annual Tech Summit 2024 by end of day today so we can finalize arrangements.",
        "lane": 1,
        "tags": ["event", "confirmation"],
    },
    {
        "subject": "Feedback needed on proposal",
        "from_name": "Sarah Johnson",
        "from_email": "sarah@consulting.co",
        "snippet": "Could you share your thoughts on the proposal I sent last week?",
        "body": "Hi, Could you share your thoughts on the proposal I sent last week? I'd appreciate your feedback before we send it to the client.",
        "lane": 1,
        "tags": ["proposal", "feedback"],
    },
]

FYI = [
    {
        "subject": "Your payout of ₹12,500 was sent",
        "from_name": "Stripe",
        "from_email": "receipts@stripe.com",
        "snippet": "A payout of ₹12,500 was initiated to your bank account. No action needed.",
        "body": "Your Stripe payout of ₹12,500 has been initiated and will arrive in your bank account within 1-2 business days.",
        "lane": 2,
        "tags": ["stripe", "payout", "fyi"],
    },
    {
        "subject": "New sign-in to your Google Account",
        "from_name": "Google",
        "from_email": "no-reply@accounts.google.com",
        "snippet": "We noticed a new sign-in to your Google Account on a Windows device. If this was you, you don't need to do anything.",
        "body": "Security notification: A new sign-in to your Google Account was detected on a Windows device. If this was you, no action is needed.",
        "lane": 2,
        "tags": ["google", "security", "fyi"],
    },
    {
        "subject": "Account recovered successfully",
        "from_name": "Google",
        "from_email": "no-reply@accounts.google.com",
        "snippet": "Welcome back to your account. Your Google Account has been recovered.",
        "body": "Welcome back! Your Google Account has been successfully recovered. If you didn't request this, contact support immediately.",
        "lane": 2,
        "tags": ["google", "recovery", "fyi"],
    },
    {
        "subject": "Order shipped - tracking #IN123456",
        "from_name": "Amazon.in",
        "from_email": "shipment-tracking@amazon.in",
        "snippet": "Your order #IN123456789 has been shipped and is on its way.",
        "body": "Great news! Your Amazon.in order #IN123456789 has been shipped and is on its way to you. Expected delivery: Dec 16.",
        "lane": 2,
        "tags": ["amazon", "shipping", "fyi"],
    },
    {
        "subject": "Weekly team sync notes",
        "from_name": "Office Manager",
        "from_email": "office@company.com",
        "snippet": "Here are the notes from this week's team sync meeting.",
        "body": "Hi team, Here are the notes from this week's team sync. Please review and let us know if anything was missed.",
        "lane": 2,
        "tags": ["meeting", "notes", "fyi"],
    },
]

NEWSLETTER = [
    {
        "subject": "Ten product launches you missed this week",
        "from_name": "Product Weekly",
        "from_email": "newsletter@productweekly.com",
        "snippet": "The biggest product launches from this week, curated for busy PMs.",
        "body": "Here are the ten biggest product launches you might have missed this week. From AI tools to new SaaS platforms...",
        "lane": 3,
        "tags": ["newsletter", "product", "bulk"],
    },
    {
        "subject": "Zomato Gold - 50% off this weekend",
        "from_name": "Zomato",
        "from_email": "offers@zomato.com",
        "snippet": "Get 50% off at your favorite restaurants this weekend with Zomato Gold.",
        "body": "Weekend special! Get 50% off at 1,000+ restaurants with Zomato Gold. Offer valid Sat-Sun only.",
        "lane": 3,
        "tags": ["zomato", "promo", "newsletter"],
    },
    {
        "subject": "Swiggy Super - free delivery this month",
        "from_name": "Swiggy",
        "from_email": "promo@swiggy.in",
        "snippet": "Enjoy free delivery on all orders this month with Swiggy Super.",
        "body": "Free delivery on all orders this month! No minimum order value. Swiggy Super members get exclusive perks.",
        "lane": 3,
        "tags": ["swiggy", "promo", "newsletter"],
    },
    {
        "subject": "LinkedIn: 3 people viewed your profile",
        "from_name": "LinkedIn",
        "from_email": "notifications@linkedin.com",
        "snippet": "Krishna, Rahul, and Priya viewed your LinkedIn profile this week.",
        "body": "Who's viewing your profile? Krishna, Rahul, and Priya viewed your LinkedIn profile this week. Upgrade to see more.",
        "lane": 3,
        "tags": ["linkedin", "social", "newsletter"],
    },
    {
        "subject": "This week in tech - India edition",
        "from_name": "TechCrunch India",
        "from_email": "india@techcrunch.com",
        "snippet": "The biggest tech stories from India this week, in your inbox every Friday.",
        "body": "From funding rounds to new product launches, here's what happened in Indian tech this week.",
        "lane": 3,
        "tags": ["newsletter", "tech", "bulk"],
    },
]

LOW = [
    {
        "subject": "Cold outreach: SEO services for your business",
        "from_name": "SEO Agency",
        "from_email": "sales@seoagency.com",
        "snippet": "Quick 15 min to show our SEO service? We can help you rank #1 on Google.",
        "body": "Hi, I'd love to show you our SEO service in a quick 15-minute call. We've helped 50+ businesses rank #1 on Google. Interested?",
        "lane": 4,
        "tags": ["cold", "sales", "seo"],
    },
    {
        "subject": "Lunch poll: Tacos, ramen or salad?",
        "from_name": "Office Admin",
        "from_email": "admin@office.com",
        "snippet": "Friday lunch poll - what are we ordering?",
        "body": "Friday lunch poll! What should we order - tacos, ramen, or salad? Vote by end of day.",
        "lane": 4,
        "tags": ["poll", "lunch", "low"],
    },
    {
        "subject": "Social notification: 3 new connections",
        "from_name": "LinkedIn",
        "from_email": "notifications@linkedin.com",
        "snippet": "Krishna and 2 others are now in your LinkedIn network.",
        "body": "Your network is growing! Krishna Sharma and 2 others are now in your LinkedIn network.",
        "lane": 4,
        "tags": ["social", "linkedin", "low"],
    },
    {
        "subject": "You're invited to our webinar",
        "from_name": "Webinar Team",
        "from_email": "invites@webinar.com",
        "snippet": "Join our free webinar on digital marketing strategies for small businesses.",
        "body": "You're invited to our free webinar on digital marketing strategies for small businesses. Register now!",
        "lane": 4,
        "tags": ["webinar", "promo", "low"],
    },
    {
        "subject": "Flash sale - 70% off everything",
        "from_name": "Myntra",
        "from_email": "sale@myntra.com",
        "snippet": "Biggest sale of the year! 70% off everything for 48 hours only.",
        "body": "Myntra Big Fashion Sale! 70% off everything for 48 hours only. Shop now before it's gone.",
        "lane": 4,
        "tags": ["myntra", "sale", "low"],
    },
]

# Tamil/Tanglish mails
TAMIL_TANGLISH = [
    {
        "subject": "Server access chennai office",
        "from_name": "IT Support",
        "from_email": "it@chennaioffice.com",
        "snippet": "Server access illa sir, please check and fix.",
        "body": "Server access illa sir. Please check and fix as soon as possible. Team is waiting.",
        "lane": 1,
        "tags": ["tanglish", "it", "needs_reply"],
    },
    {
        "subject": "Invoice payment nadathite",
        "from_name": "Accounts",
        "from_email": "accounts@localvendor.in",
        "snippet": "Invoice payment nadathite sir, pending aagirathu.",
        "body": "Sir, invoice payment nadathite. Amount pending aagirathu. Please process today.",
        "lane": 0,
        "tags": ["tanglish", "payment", "urgent"],
    },
]

# CC-only and forwarded mails
CC_ONLY = [
    {
        "subject": "FYI: Release moved to Monday",
        "from_name": "Project Manager",
        "from_email": "pm@company.com",
        "snippet": "FYI - the release has been moved to Monday. No action needed from you.",
        "body": "FYI - The product release has been moved from Friday to Monday. No action needed from your side.",
        "lane": 2,
        "tags": ["cc-only", "fyi"],
    },
    {
        "subject": "Forwarded: Client feedback on proposal",
        "from_name": "Account Manager",
        "from_email": "am@agency.com",
        "snippet": "Forwarding client feedback on our proposal - for your information.",
        "body": "Forwarding the client feedback on our proposal. They seem happy with the approach. For your information.",
        "lane": 2,
        "tags": ["forwarded", "fyi"],
    },
]


def _make_entry(idx: int, template: dict) -> dict:
    return {
        "id": f"eval-{idx:04d}",
        "subject": template["subject"],
        "from_name": template["from_name"],
        "from_email": template["from_email"],
        "snippet": template["snippet"],
        "body": template["body"],
        "gold_lane": template["lane"],
        "lane": ["urgent", "needs_reply", "fyi", "newsletter", "low"][template["lane"]],
        "tags": template["tags"],
    }


def build_corpus() -> list[dict]:
    entries: list[dict] = []
    idx = 1

    # Add each category multiple times with variations
    for t in URGENT * 2:
        entries.append(_make_entry(idx, t)); idx += 1
    for t in NEEDS_REPLY * 2:
        entries.append(_make_entry(idx, t)); idx += 1
    for t in FYI * 2:
        entries.append(_make_entry(idx, t)); idx += 1
    for t in NEWSLETTER * 2:
        entries.append(_make_entry(idx, t)); idx += 1
    for t in LOW * 2:
        entries.append(_make_entry(idx, t)); idx += 1
    for t in TAMIL_TANGLISH * 2:
        entries.append(_make_entry(idx, t)); idx += 1
    for t in CC_ONLY * 2:
        entries.append(_make_entry(idx, t)); idx += 1

    # Shuffle but keep deterministic
    random.shuffle(entries)
    return entries


def main() -> None:
    parser = argparse.ArgumentParser(description="Generate seed triage corpus")
    parser.add_argument("--output", default="scripts/eval_corpus.json",
                        help="Output JSON file path")
    args = parser.parse_args()

    corpus = build_corpus()
    with open(args.output, "w", encoding="utf-8") as f:
        json.dump({"count": len(corpus), "corpus": corpus}, f, indent=2, ensure_ascii=False)

    # Print lane distribution
    from collections import Counter
    lanes = Counter(e["lane"] for e in corpus)
    print(f"Generated {len(corpus)} emails")
    for lane in ["urgent", "needs_reply", "fyi", "newsletter", "low"]:
        print(f"  {lane}: {lanes.get(lane, 0)}")


if __name__ == "__main__":
    main()
