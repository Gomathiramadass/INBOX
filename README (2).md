# InboxPilot — AI Email & Workflow Assistant

> *Working name. Replace with your final product name.*

**Cut inbox time, not corners.** InboxPilot connects to your email and calendar, triages incoming mail, drafts replies, schedules meetings, and turns emails into tasks — always with you approving before anything is sent.

![Status](https://img.shields.io/badge/status-concept%20%2F%20pre--MVP-orange)
![License](https://img.shields.io/badge/license-TBD-lightgrey)

---

## Table of Contents

1. [Overview](#1-overview)
2. [Problem Statement](#2-problem-statement)
3. [Target Users](#3-target-users)
4. [Solution & Value Proposition](#4-solution--value-proposition)
5. [Features](#5-features)
6. [User Flow](#6-user-flow)
7. [System Architecture](#7-system-architecture)
8. [Tech Stack](#8-tech-stack)
9. [AI / NLP Design](#9-ai--nlp-design)
10. [Integrations](#10-integrations)
11. [Data Model](#11-data-model)
12. [Security, Privacy & Compliance](#12-security-privacy--compliance)
13. [Market & Competitive Landscape](#13-market--competitive-landscape)
14. [Differentiation Strategy](#14-differentiation-strategy)
15. [Monetization](#15-monetization)
16. [Validation Plan](#16-validation-plan)
17. [Roadmap](#17-roadmap)
18. [Success Metrics](#18-success-metrics)
19. [Risks & Mitigations](#19-risks--mitigations)
20. [Getting Started (Development)](#20-getting-started-development)
21. [Project Structure](#21-project-structure)
22. [Contributing](#22-contributing)
23. [License](#23-license)

---

## 1. Overview

InboxPilot is an AI assistant that sits on top of Gmail and Outlook. It reads incoming mail (with user consent), classifies it by urgency and type, drafts context-aware replies, proposes meeting times from the user's calendar, summarizes long threads, and extracts action items into a to-do list. It also reminds the user about messages that never got a reply.

**Core principle:** *AI proposes, the human approves.* No email is sent and no event is created without explicit confirmation (unless the user opts in to automation rules later).

## 2. Problem Statement

Office workers and entrepreneurs lose a large share of their day to low-value inbox work: sorting, replying, chasing follow-ups, and coordinating schedules.

- Commonly cited figures suggest knowledge workers spend roughly **2.5 hours/day** on email.
- Research on interruptions suggests it can take around **23 minutes** to refocus after one.
- Follow-ups fall through the cracks; scheduling back-and-forth wastes time.

> ⚠️ **Action item:** Source and link each statistic (and the "78% of organizations use AI" adoption figure) before using them in marketing copy.

## 3. Target Users

| Segment | Pain | Why they pay |
|---|---|---|
| Solo founders / entrepreneurs | Inbox is also sales, support, and ops | Time is money; no assistant |
| Executives & managers | High volume, constant meeting requests | Scheduling and triage |
| Client-facing professionals (agencies, consultants, recruiters, real-estate) | Many threads, follow-up dependent | Missed replies = lost revenue |
| Small teams (later) | Shared inboxes, handoffs | Team plans, analytics |

**Recommended beachhead:** pick **one** niche (e.g., agency owners or recruiters) for the first 100 customers rather than targeting "all email users."

## 4. Solution & Value Proposition

One place to **triage → respond → schedule → track**:

- **For the overwhelmed:** see only what matters first.
- **For the busy:** replies and meeting invites drafted in seconds.
- **For the forgetful:** nothing falls through the cracks; unanswered mail resurfaces.

## 5. Features

### MVP (v0.1)
- Gmail (and/or Outlook) OAuth connection, plus Google/Microsoft Calendar
- **Smart triage:** classify into `Urgent`, `Needs Reply`, `FYI`, `Newsletter/Promo`, `Low Priority`
- **Draft reply:** one-click AI draft in the user's tone; edit, then send
- **Thread summary:** 2-4 line summary plus key asks and deadlines
- **Meeting scheduling:** detect scheduling intent, propose slots from calendar availability, create the event on approval
- Approval-first UI for all outbound actions

### v1.0
- **Email → To-do:** auto-extract action items with due dates
- **Unanswered-message reminders:** configurable ("remind me if no reply in 3 days")
- **Tone/style learning** from the user's sent mail
- **Daily digest:** morning briefing of priorities, meetings, and follow-ups
- Snooze, labels/folders sync, keyboard shortcuts
- Browser extension (Gmail/Outlook web) and mobile app

### v2.0 (Premium / Team)
- Custom domain support and shared inboxes
- Advanced analytics (response time, time saved, email volume trends)
- Automation rules ("auto-reply to X category with template Y after approval-once")
- Integrations: Slack, Notion, Asana, Trello, CRM (HubSpot, Salesforce)
- Team admin, SSO/SAML, audit logs, enterprise licensing

## 6. User Flow

```
Connect email + calendar (OAuth)
        │
        ▼
Initial sync (recent mail + calendar, background)
        │
        ▼
Incoming emails classified → important ones highlighted
        │
        ├── "Draft a reply" ───► AI draft ──► User edits/approves ──► Send
        ├── "Schedule a meeting" ► Proposed slots ► Approve ► Event + invite
        ├── "Summarize thread" ──► Summary + action items
        └── Auto-detected tasks ─► To-do list + reminders
```

## 7. System Architecture

```
┌──────────────┐     ┌─────────────────┐     ┌────────────────────┐
│ Web app /    │◄───►│  API Gateway    │◄───►│  Core Backend      │
│ Extension /  │     │  (Auth, rate    │     │  (REST/GraphQL)    │
│ Mobile       │     │   limiting)     │     └─────────┬──────────┘
└──────────────┘     └─────────────────┘               │
                                                       ▼
        ┌──────────────────┬──────────────────┬───────────────────┐
        │ Email Sync       │ AI Service       │ Scheduler/Reminder│
        │ (Gmail/Graph     │ (classify, draft,│ (jobs, follow-up  │
        │  webhooks, queue)│  summarize, RAG) │  tracking)        │
        └────────┬─────────┘────────┬─────────┴─────────┬─────────┘
                 ▼                  ▼                   ▼
          Message queue        LLM provider(s)      Calendar APIs
                 │
                 ▼
     PostgreSQL + Redis + Object storage (encrypted)
```

**Key design points**
- **Webhook-driven sync** (Gmail Pub/Sub push, Microsoft Graph subscriptions) with polling fallback
- **Queue-based processing** so spikes in email don't block the UI
- **Minimal retention:** store metadata, embeddings, and summaries; avoid storing full bodies longer than needed (see §12)
- **Model abstraction layer** so providers can be swapped or mixed

## 8. Tech Stack

*(Suggested; adjust to team skills.)*

| Layer | Suggestion |
|---|---|
| Frontend | React / Next.js + TypeScript; Chrome extension (Manifest V3) |
| Mobile | React Native or Flutter (post-MVP) |
| Backend | Node.js (NestJS) or Python (FastAPI) |
| Database | PostgreSQL (+ pgvector for embeddings) |
| Cache / Queue | Redis; BullMQ / Celery / SQS |
| AI | Hosted LLM APIs (e.g., Claude) for drafting/summarizing; small fine-tuned or prompted classifier for triage |
| Auth | OAuth 2.0 (Google, Microsoft); session via JWT/OIDC |
| Infra | Docker, AWS/GCP, Terraform, GitHub Actions |
| Observability | OpenTelemetry, Sentry, structured logging |

## 9. AI / NLP Design

| Task | Approach | Notes |
|---|---|---|
| Triage / classification | LLM with a structured-output prompt, or a lightweight classifier trained on user feedback | Start with prompts; add per-user learning from corrections |
| Draft replies | LLM with thread context + user style samples + calendar/context | Always show draft; never auto-send in MVP |
| Thread summarization | LLM, chunked for long threads | Output: summary, asks, deadlines, decisions |
| Task extraction | Structured extraction (title, due date, owner) | Confidence score; low-confidence items are suggestions only |
| Scheduling intent | Intent detection plus date/time parsing; availability from calendar | Handle time zones explicitly |
| Style personalization | Retrieval over the user's sent mail (few-shot) | Opt-in |

**Quality & safety**
- Evaluation set of labeled emails; track precision/recall for "urgent" (false negatives are costly)
- Hallucination guards: drafts may only reference facts present in the thread or user-provided context
- Prompt-injection defenses: treat email content as **untrusted data**; never let email text trigger tool actions without user approval
- Human-in-the-loop feedback (👍/👎, edits) logged for improvement

## 10. Integrations

- **Gmail API** (+ Pub/Sub push) and **Google Calendar API**
- **Microsoft Graph** (Outlook mail, calendar)
- **Later:** Slack, Notion, Asana/Trello, HubSpot/Salesforce, Zoom/Meet links

> ⚠️ **Gmail restricted scopes** (reading mail) require Google OAuth verification and an annual third-party security assessment (CASA). Budget time and money for this *before* public launch.

## 11. Data Model (simplified)

```
User(id, email, plan, settings)
Account(id, user_id, provider, oauth_tokens[encrypted], sync_state)
Thread(id, account_id, provider_thread_id, summary, last_message_at)
Message(id, thread_id, from, to, subject, snippet, category, priority, received_at)
Draft(id, message_id, body, status[proposed|edited|sent|discarded])
Task(id, user_id, source_message_id, title, due_at, status)
Reminder(id, message_id, remind_at, type[no_reply|task|meeting])
CalendarEvent(id, account_id, provider_event_id, start, end, attendees)
Feedback(id, user_id, target_type, target_id, rating, correction)
```

## 12. Security, Privacy & Compliance

Trust is the product. Plan for these from day one:

- **Encryption:** TLS in transit; AES-256 at rest; OAuth tokens in a secrets manager/KMS
- **Least privilege:** request minimum scopes; offer read-only mode
- **Data minimization & retention:** configurable retention; one-click disconnect and delete
- **No training on user data** without explicit opt-in; state this clearly in the policy
- **LLM vendor terms:** use zero-data-retention / no-training agreements
- **Compliance roadmap:** GDPR/CCPA, SOC 2 Type II (needed for enterprise), DPA templates
- **Auditability:** log every AI action and user approval
- **Prompt-injection and exfiltration safeguards** (see §9)

## 13. Market & Competitive Landscape

**Market:** Billions of email users; rapid AI adoption in the workplace; proven willingness to pay $10-$30/user/mo for productivity tools.

**Competitor categories** *(verify current features and pricing before finalizing)*:

| Category | Examples |
|---|---|
| Premium email clients with AI | Superhuman, Shortwave, Spark, Notion Mail |
| Built-in suite AI | Gmail (Gemini), Outlook (Microsoft Copilot) |
| AI email assistants | Fyxer, Lindy, and similar newer entrants |
| Scheduling / calendar AI | Calendly, Reclaim, Motion, Clockwise |
| Writing assistants | Grammarly, Flowrite, general-purpose chatbots |
| Follow-up tools | Boomerang, SaneBox |

**Honest takeaway:** the idea that "no one bundles triage + drafts + scheduling + tasks" is **no longer true**. Differentiation must come from niche focus, workflow depth, and trust, not from the feature list alone.

## 14. Differentiation Strategy

1. **Vertical focus:** tailor templates, classifications, and workflows to one profession (e.g., recruiters: candidate vs. client vs. vendor email).
2. **Email → Action pipeline:** best-in-class conversion from email to task, meeting, and tracked follow-up (closing the loop is the moat, not drafting).
3. **Cross-client neutrality:** works across Gmail *and* Outlook, which suite-owned AI won't do well.
4. **Trust-first design:** transparent approvals, local-first or minimal-retention options, clear privacy posture.
5. **Measurable ROI:** show "hours saved" in-product to justify the subscription.

## 15. Monetization

| Plan | Price (indicative) | Includes |
|---|---|---|
| Free / Trial | $0 (14-day trial or limited usage) | Triage, limited drafts/summaries |
| Pro | $10-$20 / user / month | Unlimited drafts, scheduling, tasks, reminders, digest |
| Team | $25-$40 / user / month | Shared inbox, analytics, integrations, admin |
| Enterprise | Custom | SSO, audit logs, custom domain, SLAs, DPA, on-prem/VPC options |

**Unit economics watch-out:** LLM inference cost per active user scales with email volume. Model cost per user per month and set fair-use limits or route simple tasks to smaller/cheaper models.

## 16. Validation Plan

Validate demand **before** building the full product.

1. **Landing page + waitlist** ("Try AI Inbox"), with a clear niche message. *Target: 5-10% visitor-to-signup conversion on qualified traffic.*
2. **Ad test** ("Cut email time in half with AI") on a small budget across 2-3 audience segments. Track CTR, cost per signup, and which niche responds best.
3. **Concierge MVP:** a human assistant (or you plus lightweight tooling) manually triages, drafts, and schedules for 5-10 test users for 1-2 weeks.
   - Measure: time saved (self-reported + tracked), % of drafts accepted, willingness to pay.
   - Ask: *"Would you be disappointed if this went away?"* (≥40% "very disappointed" is a strong signal.)
4. **Wizard-of-Oz upgrade:** semi-automate with scripts and an LLM, with a human reviewing outputs.
5. **Pricing test:** pre-sell annual plans or collect card-on-file deposits from early users.

**Go / no-go criteria (example):** ≥20 engaged concierge users, ≥30% willing to pre-pay, and measurable time saved ≥ 30 min/day.

## 17. Roadmap

| Phase | Timeline (est.) | Goals |
|---|---|---|
| 0. Validation | Weeks 1-4 | Landing page, ads, concierge MVP |
| 1. MVP | Months 2-4 | Gmail + Calendar, triage, drafts, summaries, scheduling, approval UI; private beta |
| 2. Beta | Months 4-7 | Tasks, reminders, daily digest, Outlook, Chrome extension; security review / CASA |
| 3. Launch | Months 7-9 | Public launch, billing, onboarding, analytics |
| 4. Scale | Months 9-18 | Team plans, integrations, mobile app, SOC 2, enterprise |

## 18. Success Metrics

- **Activation:** % of users who connect email and approve ≥1 draft in the first session
- **Engagement:** drafts accepted per week; DAU/WAU
- **Value:** self-reported and measured time saved; inbox-zero rate
- **Quality:** triage precision/recall (especially "urgent"); draft acceptance without edits
- **Business:** trial → paid conversion, MRR, churn, CAC payback, gross margin after inference cost
- **Trust:** opt-out/disconnect rate, privacy-related support tickets

## 19. Risks & Mitigations

| Risk | Impact | Mitigation |
|---|---|---|
| Google/Microsoft bundle similar features | High | Niche focus, cross-client support, deeper workflows |
| Privacy/trust concerns | High | Minimal retention, transparent controls, SOC 2, no-training guarantees |
| Gmail verification/CASA cost & delay | Medium | Start early; consider Outlook-first or IMAP fallback |
| AI errors (missed urgent mail, bad drafts) | High | Approval-first UX, confidence thresholds, feedback loops |
| Prompt injection via email content | High | Treat content as untrusted; no autonomous actions |
| High inference costs | Medium | Tiered models, caching, usage limits |
| Complex integrations / high engineering effort | Medium | Ship narrow MVP; one provider first |

## 20. Getting Started (Development)

> Placeholder: update commands to match the chosen stack.

**Prerequisites:** Node.js 20+ (or Python 3.11+), Docker, PostgreSQL, Redis, a Google Cloud project (Gmail & Calendar APIs enabled) and/or an Azure app registration (Microsoft Graph).

```bash
# 1. Clone
git clone https://github.com/<your-org>/inboxpilot.git
cd inboxpilot

# 2. Configure environment
cp .env.example .env
# Fill in:
#   GOOGLE_CLIENT_ID, GOOGLE_CLIENT_SECRET
#   MS_CLIENT_ID, MS_CLIENT_SECRET
#   DATABASE_URL, REDIS_URL
#   LLM_API_KEY
#   ENCRYPTION_KEY

# 3. Start dependencies
docker compose up -d

# 4. Install & run
npm install
npm run db:migrate
npm run dev
```

**Testing**
```bash
npm test            # unit tests
npm run test:e2e    # end-to-end
npm run eval        # AI evaluation suite (labeled email set)
```

## 21. Project Structure

```
inboxpilot/
├── apps/
│   ├── web/            # Web app (Next.js)
│   ├── extension/      # Browser extension
│   └── mobile/         # Mobile app (later)
├── services/
│   ├── api/            # Core backend
│   ├── sync/           # Email/calendar sync workers
│   ├── ai/             # Classification, drafting, summarization
│   └── scheduler/      # Reminders & follow-up jobs
├── packages/
│   ├── shared/         # Types, utils
│   └── prompts/        # Versioned prompts & eval sets
├── infra/              # Terraform, Docker, CI
├── docs/               # Architecture, privacy, API docs
├── .env.example
└── README.md
```

## 22. Contributing

1. Fork the repo and create a feature branch (`feat/your-feature`)
2. Follow the code style (lint + format hooks)
3. Add tests (and eval cases for AI changes)
4. Open a pull request describing the change and its impact on privacy/security

Please report security issues privately to `security@yourdomain.com`, not via public issues.

## 23. License

TBD. Options: proprietary (commercial SaaS), or a source-available / open-core model.

---

*This document is a living plan. Update the competitive analysis, pricing, and statistics as validation results come in.*
