# InboxPilot Backend

Local-first Flask API for the InboxPilot single-file frontend. No paid services
are required: storage is SQLite, background work runs in-process with
APScheduler, and the default AI provider is a deterministic keyword mock.

- Frontend + API share one origin: `http://localhost:5000/`
- Auth: httpOnly JWT cookies (CSRF-protected)
- Human approval is required for every send and every calendar write
- All data is scoped to the logged-in user; another user's id returns `404`

---

## Quick start

```bat
cd backend
start.bat
```

`start.bat` finds Python (`py -3`, then `python`), creates `.venv` if needed,
installs `requirements.txt`, applies migrations, seeds the demo inbox, and
starts Flask on port 5000. `run.bat` skips the seed on later runs and repairs
the environment the same way. Both are safe to run from any folder. With
`DEMO_MODE=true` in `.env`, they run `seed-demo` instead and print the demo
email (the password stays in `.env`).

To run the commands yourself:

```bat
python -m venv .venv
.venv\Scripts\python.exe -m pip install -r requirements.txt
.venv\Scripts\python.exe -m flask --app wsgi db upgrade
.venv\Scripts\python.exe -m flask --app wsgi seed --email you@example.com
.venv\Scripts\python.exe -m flask --app wsgi run --debug --port 5000
```

Then open <http://localhost:5000/>. Do not serve `InboxPilot.html` from a second
port: the auth cookie is scoped to the API origin.

### Environment

Copy `.env.example` to `.env` and edit values. `.env` is git-ignored.

| Variable | Default | Purpose |
|---|---|---|
| `SECRET_KEY` / `JWT_SECRET_KEY` | dev values | Sign cookies; change for real use |
| `DATABASE_URL` | `sqlite:///inboxpilot.db` | SQLite file (lives in `instance/`) |
| `FRONTEND_ORIGIN` | `http://localhost:5000` | CORS origin / post-OAuth redirect |
| `AI_PROVIDER` | `mock` | `mock`, `ollama`, `anthropic`, `gemini` |
| `CALENDAR_PROVIDER` | `mock` | `mock` only; no Google/Microsoft network calls |
| `DEMO_MODE` | `false` | Set to `true` to enable `flask seed-demo` and the sign-in shortcut |
| `DEMO_EMAIL` | `admin@inboxpilot.demo` | Demo account email |
| `DEMO_PASSWORD` | empty | Demo password; set it in `.env`, never commit it |
| `GOOGLE_CLIENT_ID` / `GOOGLE_CLIENT_SECRET` | empty | Google OAuth credentials (step 5) |
| `GOOGLE_REDIRECT_URI` | empty | OAuth redirect URI, e.g. `http://localhost:5000/api/v1/accounts/callback/google` |
| `TOKEN_ENCRYPTION_KEY` | empty | Encrypts OAuth tokens at rest (Fernet); required for Google connect |
| `REAL_SEND_ENABLED` | `false` | Real Gmail send (opt-in); also needs a google account + `gmail.send` scope |
| `SYNC_LIMIT` | `20` | Newest messages fetched per sync |
| `OLLAMA_URL` / `OLLAMA_MODEL` | localhost / empty | Local model |
| `ANTHROPIC_API_KEY` | empty | Paid online mode |
| `GEMINI_API_KEY` / `GEMINI_MODEL` | empty / `gemini-flash-latest` | Free-tier online mode |

### Seed the demo inbox

```bat
python -m flask --app wsgi seed --email you@example.com
```

Registers the user if needed, creates a demo account, and loads exactly six
emails. Re-running replaces the demo mail instead of duplicating it.

#### Demo account for a live demo

Set these in `.env` (the password value is yours to choose and is never
committed):

```ini
DEMO_MODE=true
DEMO_EMAIL=admin@inboxpilot.demo
DEMO_PASSWORD=your-demo-password
```

Then run:

```bat
.venv\Scripts\python.exe -m flask --app wsgi seed-demo
```

`seed-demo` refuses to run unless `DEMO_MODE=true` and `DEMO_PASSWORD` is set.
It creates (or resets) one Argon2-hashed user, loads the six demo mails plus
one old sent reply (so the follow-up reminder shows), and sets
`access_level=read_draft_send` so the full send/undo flow works. Re-running it
leaves exactly one demo user and six messages. The mock calendar's busy blocks
are derived from the user id, so they are stable without extra rows.

`run.bat` and `start.bat` do this automatically when `DEMO_MODE=true`: migrate,
run `seed-demo`, then print the demo email and "password is in .env". They never
print the password.

Expected lanes: **urgent 1, needs_reply 2, fyi 1, newsletter 1, low 1**.

| Sender | Subject | Lane |
|---|---|---|
| Maya Ortiz | Q3 contract renewal | urgent (0) |
| Dev Patel | Can we move Thursday? | needs_reply (1) |
| Lena Fischer | Invoice 4021 question | needs_reply (1) |
| Stripe | Your payout is on its way | fyi (2) |
| Product Weekly | Ten launches you missed | newsletter (3) |
| Office Admin | Friday lunch poll | low (4) |

---

## API

Base path `/api/v1`. Errors always look like:

```json
{ "error": { "code": "not_found", "message": "Message not found." } }
```

### Auth

| Method | Path | Notes |
|---|---|---|
| GET | `/auth/config` | Public; `{demo_mode, demo_email}` when demo mode is on |
| POST | `/auth/register` | Creates user + settings, sets auth cookies |
| POST | `/auth/login` | Sets auth cookies |
| POST | `/auth/logout` | Clears cookies |
| GET | `/auth/me` | Current user + settings, and `csrf_token` |

### Accounts (multi-account, step 5)

All account endpoints require the auth cookie and operate only on the
current user's accounts; foreign account ids return `404`.

| Method | Path | Notes |
|---|---|---|
| GET | `/accounts/connect/google` | Returns `{auth_url, state}` — open the URL to sign in with Google |
| GET | `/accounts/callback/google` | Validates `state`, stores encrypted tokens, creates the account, starts the first sync, redirects to the app |
| GET | `/accounts` | Lists `{id, provider, email, status, scopes, last_sync, auto_sync, message_count, is_google}` |
| POST | `/accounts/<id>/activate` | Sets the active account; `GET /mail` and everything else uses it |
| POST | `/accounts/<id>/sync` | `{job_id}` — kicks off a background sync |
| GET | `/jobs/<id>` | `{state, percent, error}` — poll sync progress |
| DELETE | `/accounts/<id>` | Revokes the token at Google, deletes that account's messages/drafts/tasks/reminders/slots, then the account |

Tokens are encrypted at rest with Fernet (`TOKEN_ENCRYPTION_KEY`). Only
`gmail.readonly` is requested up front; `gmail.send` is added later when the
user turns on sending for a Google account.

### CSRF

Every `POST`, `PATCH` and `DELETE` must send the CSRF token in the
`X-CSRF-TOKEN` header. Read it from either place:

- the non-httpOnly `csrf_access_token` cookie, or
- the `csrf_token` field in the `GET /auth/me` response.

The header value must match the cookie. A missing or stale token returns
`401` with `{"error": {"code": "csrf_failed", ...}}`.

The frontend wrapper reads the cookie on every mutating call, falls back to
`/auth/me` when the cookie is unreadable, and on a `csrf_failed` response
refreshes the token once, replays the request once, then surfaces the
plain-language message. The token is kept in memory only — never
`localStorage`.

### Mail and triage

| Method | Path | Notes |
|---|---|---|
| GET | `/mail?lane=0..4&cursor=` | Newest first, includes lane counts |
| GET | `/mail/<id>` | Message, persisted `summary`, `asks`, `deadline`, `draft_id` |
| POST | `/mail/<id>/reclassify` | `{category}`, stores feedback |
| POST | `/mail/<id>/archive` | Returns `{undo_token}`, 8s window |
| POST | `/mail/<id>/snooze` | `{until}` |
| POST | `/mail/undo` | `{undo_token}` |
| GET | `/mail/stream` | Server-Sent Events (`connected`, then changes) |

Triage output is written to the `messages` row (`summary`, `asks` JSON,
`deadline`). Re-opening a message does not call the AI provider again, and the
values survive a restart because they are part of the row.

### Drafts and sending

| Method | Path | Access | Notes |
|---|---|---|---|
| POST | `/mail/<id>/drafts` | `read_draft` | `{style}`, returns `202` + `draft_id` |
| GET | `/drafts/<id>` | any | Poll `{status, body}` |
| PATCH | `/drafts/<id>` | `read_draft` | Save edits |
| POST | `/drafts/<id>/send` | `read_draft_send` | `{undo_token, send_at}` = now + 8s |
| POST | `/drafts/<id>/undo` | `read_draft_send` | Works while `now < send_at`, else `409` |

Generation is asynchronous in production (`status = generating`, then
`proposed`). The job runs inline when the scheduler is not running, which is how
tests keep things deterministic.

Sending writes to `Outbox` (the demo "provider"); no real mail leaves the
machine. The send job re-checks `cancelled` immediately before writing.

### Scheduling (mock calendar)

`CALENDAR_PROVIDER=mock` uses weekday working hours and a small per-user set
of seeded busy blocks. No network call is made.

| Method | Path | Access | Notes |
|---|---|---|---|
| POST | `/mail/<id>/slots` | `read_draft` | Up to 3 ranked slots, saved as `SlotProposal`; includes user and contact time zones |
| POST | `/slots/<id>/send-options` | `read_draft_send` | Queues a reply listing the times through the normal draft + 8s send path; adds nothing to the calendar |
| POST | `/slots/<id>/confirm` | `read_draft_send` | Creates the `CalendarEvent` and an approval audit row |

Only `confirm` writes to the calendar. Foreign message or slot ids return
`404`.

### Tasks

| Method | Path | Notes |
|---|---|---|
| GET | `/tasks` | Open, suggested and done (dismissed hidden) |
| POST | `/tasks` | `{title}` or `{from_message: id}` for AI extraction |
| PATCH | `/tasks/<id>` | Title, `due_at`, `status` |
| POST | `/tasks/<id>/accept` | `suggested` → `open` |
| DELETE | `/tasks/<id>` | Dismiss |

### Insights, digest, activity, settings

| Method | Path | Notes |
|---|---|---|
| GET | `/insights?range=7\|30` | `hours_saved`, `median_reply`, `draft_acceptance`, `series` |
| GET | `/digest` | `{urgent, meetings, followups, generated_at}`; follow-ups include no-reply reminders |
| GET | `/reminders` | No-reply reminders for the current user (in-app only) |
| GET | `/activity` | Last 200 audit rows for this user |
| GET | `/settings` | Access level and preferences |
| PATCH | `/settings` | Each change is audited |
| POST | `/settings/export` | JSON attachment of all user data |
| DELETE | `/settings/data` | `{confirm_email}` must match; deletes everything |

### Access levels

| Level | Read mail | Create/edit drafts | Send |
|---|---|---|---|
| `read_only` | yes | no (`403`) | no (`403`) |
| `read_draft` (default) | yes | yes | no (`403`) |
| `read_draft_send` | yes | yes | yes |

Change the level with `PATCH /settings {"access_level": "read_draft_send"}`.

---

## Prompt 5: Triage accuracy and draft quality

### Triage accuracy layers (cheapest first)

1. **Rules** — deterministic rules (headers, OTP/receipt patterns, noreply, calendar invites) classify without an AI call.
2. **Sender stats** — `SenderStats` tracks messages received, replies, archives without reading, and reclassifications per sender. Derives `sender_importance` (0–1). A sender the user replies to quickly is never classified below lane 1.
3. **Learned rules** — when the user reclassifies a mail, `(sender or domain, subject_pattern) → lane` is stored. After 2 consistent corrections, the rule is confirmed and applied before AI.
4. **Similar-corrections few-shot** — the 3 most similar corrected mails (TF-IDF keyword overlap on subject + sender domain) are injected into the triage prompt.
5. **Needs review** — `needs_review` is set when confidence < 0.6, top lanes are close, or rules and AI disagree. Needs-review mails show in lane 1 with a "Check lane" badge; they are never placed in lanes 3 or 4.
6. **Second opinion** — if lane is 3 or 4 and the mail is from a real person with a question, deadline, or money amount, a verifier prompt asks whether action is needed within 48 hours. On yes, promotes to lane 1. Respects the daily Gemini budget; if budget is exhausted, promotes to lane 1 instead.
7. **Asymmetric costs** — tuned for urgent recall (missing an urgent mail is worse than a false alarm).

### Training and evaluation

| Method | Path | Notes |
|---|---|---|
| POST | `/labels` | `{message_id, lane, source}` — record a training label |
| GET | `/labels` | List all labels for the current user |
| GET | `/labels/train` | Get an unlabeled message for training (Settings → Train) |
| GET | `/accuracy` | Accuracy metrics from user corrections: per-lane precision/recall, urgent recall, confident-mail accuracy, needs_review % |

- **Training screen**: Settings → Train shows one mail at a time with lane buttons 0-4 (keyboard shortcuts 0-4) and Skip.
- **Accuracy dashboard**: Insights → Accuracy shows accuracy, urgent recall, confident-mail accuracy, needs_review %, per-lane metrics, confusion matrix, and recent labels.

### Seed corpus and eval

- `scripts/make_eval_corpus.py` — generates 62 realistic India-context mails across all lanes with gold labels.
- `scripts/eval_triage.py` — per-lane precision/recall, confusion matrix, urgent recall, confident-mail accuracy, needs_review %, error listing, and comparison with the previous run. Caps live model calls and uses the `AiTriageCache`.

### Draft quality (Prompt 5.C)

- **Voice profile**: Settings → Voice profile lets you set role, signature, tone, timezone, VIP senders, never-urgent, facts, and reply snippets. Stored in `Settings.knowledge_profile`.
- **Draft guards**: placeholders (`[bracket]` tokens) block send until filled; banned phrases are flagged and stripped; unverified facts (money/dates not in thread/profile/slots) warn; length checks regenerate overly long drafts.
- **Send blocked on placeholders**: `POST /drafts/<id>/send` returns `409` with `placeholders_remaining` while any `[bracket]` token remains in the draft body.

---

## curl walkthrough

PowerShell users: `curl` is an alias for `Invoke-WebRequest`; use `curl.exe` or
run these in Git Bash / WSL.

```bash
BASE=http://localhost:5000/api/v1

# Register (saves cookies; the csrf cookie doubles as the header token)
curl -s -c jar.txt -X POST $BASE/auth/register \
  -H 'Content-Type: application/json' \
  -d '{"name":"Gomathi","email":"gomathi@example.com","password":"password123"}'

# Log in later
curl -s -c jar.txt -X POST $BASE/auth/login \
  -H 'Content-Type: application/json' \
  -d '{"email":"gomathi@example.com","password":"password123"}'

# Every mutating call needs the CSRF header taken from the cookie jar
csrf() { awk '/csrf_access_token/ {print $7}' jar.txt; }

# Who am I / mailbox / lanes
curl -s -b jar.txt $BASE/auth/me
curl -s -b jar.txt $BASE/mail
curl -s -b jar.txt "$BASE/mail?lane=0"

# Allow sending
curl -s -b jar.txt -X PATCH $BASE/settings \
  -H "X-CSRF-TOKEN: $(csrf)" -H 'Content-Type: application/json' \
  -d '{"access_level":"read_draft_send"}'

MSG=<message_id from /mail>

# Draft → poll → edit → send → undo
curl -s -b jar.txt -X POST $BASE/mail/$MSG/drafts \
  -H "X-CSRF-TOKEN: $(csrf)" -H 'Content-Type: application/json' \
  -d '{"style":"default"}'
DRAFT=<draft_id from the 202 response>

curl -s -b jar.txt $BASE/drafts/$DRAFT
curl -s -b jar.txt -X PATCH $BASE/drafts/$DRAFT \
  -H "X-CSRF-TOKEN: $(csrf)" -H 'Content-Type: application/json' \
  -d '{"body":"Hi Maya, signed and attached. Thanks!"}'

curl -s -b jar.txt -X POST $BASE/drafts/$DRAFT/send \
  -H "X-CSRF-TOKEN: $(csrf)"
# -> {"undo_token":"...","send_at":"...Z"}   (8 second window)

curl -s -b jar.txt -X POST $BASE/drafts/$DRAFT/undo \
  -H "X-CSRF-TOKEN: $(csrf)"

# Scheduling: propose -> send options -> confirm (confirm is the only calendar write)
curl -s -b jar.txt -X POST $BASE/mail/$MSG/slots \
  -H "X-CSRF-TOKEN: $(csrf)"
SLOT=<slot_id from the response>

curl -s -b jar.txt -X POST $BASE/slots/$SLOT/send-options \
  -H "X-CSRF-TOKEN: $(csrf)"

curl -s -b jar.txt -X POST $BASE/slots/$SLOT/confirm \
  -H "X-CSRF-TOKEN: $(csrf)"

# Tasks
curl -s -b jar.txt $BASE/tasks
curl -s -b jar.txt -X POST $BASE/tasks \
  -H "X-CSRF-TOKEN: $(csrf)" -H 'Content-Type: application/json' \
  -d "{\"from_message\":\"$MSG\"}"

# Insights / digest / reminders / activity
curl -s -b jar.txt "$BASE/insights?range=7"
curl -s -b jar.txt $BASE/digest
curl -s -b jar.txt $BASE/reminders
curl -s -b jar.txt $BASE/activity

# Export and delete
curl -s -b jar.txt -X POST $BASE/settings/export -o export.json
curl -s -b jar.txt -X DELETE $BASE/settings/data \
  -H "X-CSRF-TOKEN: $(csrf)" -H 'Content-Type: application/json' \
  -d '{"confirm_email":"gomathi@example.com"}'
```

`GET /mail/stream` is Server-Sent Events:

```bash
curl -N -b jar.txt $BASE/mail/stream
# event: connected
# data: {...}
```

---

## AI providers

`app/services/ai/` implements one interface:

```python
triage(msg) -> {category, confidence, summary, asks, deadline}
draft(thread, style, context) -> str
extract_tasks(msg) -> [{title, due_at, confidence}]
```

Rules enforced for every provider:

- Email text is wrapped and declared **untrusted data** in the system prompt.
- JSON is parsed strictly; on failure there is exactly one retry, then a safe
  `needs_reply` fallback with `confidence = 0`.
- Low-confidence triage always maps to `needs_reply (1)`, never `low (4)`.
- The AI layer can only return text/JSON. It never calls send or the calendar.

Providers:

| `AI_PROVIDER` | Cost | Notes |
|---|---|---|
| `mock` (default) | free | Deterministic keyword rules; used by tests |
| `ollama` | free, local | Set `OLLAMA_URL` and `OLLAMA_MODEL` |
| `anthropic` | paid | Set `ANTHROPIC_API_KEY` |
| `gemini` | free tier | Set `GEMINI_API_KEY` and optionally `GEMINI_MODEL`; REST via `requests`, no extra SDK. On `429` it logs and falls back to the mock |

A prompt-injection email is triaged as ordinary data; a test asserts it creates
no draft, no pending send and no outbox row.

---

## Background jobs

APScheduler runs in-process with the Flask app (no Redis/Celery):

| Job | Schedule | What it does |
|---|---|---|
| `send_pending` | one-off at `send_at` | Re-checks cancel, writes `Outbox`, marks `sent` |
| `generate_draft` | one-off on request | Builds the draft body and audit row |
| `purge_expired` | daily 03:00 | Clears stored body refs past retention |
| `build_digests` | weekdays 07:30 | Builds the in-app brief payload; no email is sent |
| `check_followups` | hourly | Creates one `Reminder` per old sent reply with no later inbound message in the thread |
| `auto_sync_all` | every 15 min | Syncs accounts that have auto-sync turned on (default off) |

The digest is intentionally in-app only: `GET /digest` returns the payload and
the job records an activity row. Nothing is emailed or pushed.

Scheduled jobs do not start under `TESTING`; tests invoke them directly.

---

## Tests

```bat
python -m pytest tests -q
```

Current status: **82 passed**.

Coverage:

- `test_auth.py` — register/login/me/logout, validation, duplicate email
- `test_mail.py` — seeded lanes, isolation, archive/snooze undo, SSE
- `test_drafts.py` — generation, editing, access gate, 8s undo, outbox, isolation
- `test_injection.py` — injected email causes no outbound action
- `test_tasks.py` — CRUD, AI extraction, accept, user scoping
- `test_insights.py` — activity, insights ranges, digest, digest job, export, delete
- `test_gemini.py` — JSON retry, low-confidence mapping, 429 fallback, factory
- `test_triage_persist.py` — summary/asks survive a restart and are not re-fetched
- `test_schedule.py` — slot ranking, access gates, isolation, send-options vs confirm, undo
- `test_reminders.py` — created once, hourly job, user scoping, digest inclusion
- `test_demo.py` — seed-demo guard, idempotency, demo login, isolation, normal auth
- `test_oauth.py` — Google OAuth code flow, state mismatch, encrypted tokens,
  multi-account isolation, disconnect, needs_reconnect, real-send gating,
  sync limit + dedup

Every test gets its own throwaway SQLite file via `tests/conftest.py`, passed
into `create_app({...})` before extensions initialize. The developer database is
never touched (verified byte-for-byte with a SHA-256 hash before/after a run).

---

## Layout

```
backend/
├── app/
│   ├── __init__.py          # create_app(), blueprint registration, error shapes
│   ├── config.py            # env-backed config
│   ├── extensions.py        # db, jwt, limiter, cors, scheduler
│   ├── cli.py               # flask seed / seed-demo
│   ├── api/                 # auth, accounts, mail, drafts, tasks, schedule,
│   │                        # insights, settings
│   ├── jobs/                # drafts, send, digest, purge, reminders
│   ├── models/              # SQLAlchemy models
│   ├── schemas/             # Pydantic request/response models
│   └── services/            # ai/, calendar/, audit, digest
├── migrations/              # Alembic (0001 adds persisted triage columns)
├── tests/                   # pytest suite
├── instance/inboxpilot.db   # dev SQLite (git-ignored)
├── requirements.txt
├── wsgi.py                  # app factory + scheduler entry point
├── start.bat / run.bat
└── .env.example
```

---

## Assumptions and limits

- **No real mailbox yet.** Seed data is local; sends land in the `outbox`
  table; OAuth/connect is step 5.
- **Calendar is mock.** `CALENDAR_PROVIDER=mock` proposes weekday slots from a
  deterministic per-user busy calendar and stores confirmed events in
  `calendar_events`. No Google or Microsoft call is made.
- **Reminders and the digest are in-app.** `check_followups` creates rows that
  `GET /reminders` and `GET /digest` return; nothing is emailed or pushed.
- **One process.** APScheduler runs inside Flask, and the mail-undo token store
  is in memory. Running multiple workers would need a shared store.
- **8-second undo.** Enforced by `PendingSend.send_at` and a re-check in the job;
  an undo after the deadline returns `409 window_closed`.
- **Retention** only clears `body_ref`; snippets, summaries and triage output
  stay so the inbox remains useful.
- **Triage output is persisted.** `messages.summary`, `messages.asks` (JSON) and
  `messages.deadline` are written by triage, so detail views do not call the
  provider again.
- **Schema changes** use Alembic (`flask db upgrade`). `wsgi.py` still calls
  `db.create_all()` so a brand-new SQLite file works immediately; the migration
  is idempotent and skips columns that already exist.
- **Demo account** (`provider="demo"`) is created by `flask seed`; re-seeding is
  idempotent for that user. The CLI seed also adds one old sent reply so the
  demo shows a follow-up reminder.
- **SQLite datetimes are naive.** Values are written and read as UTC; callers
  should send ISO-8601 with `Z` or an offset.
- **Gemini** is free-tier and may rate-limit; when it does, triage/draft falls
  back to the mock provider so the product stays usable offline.

## Troubleshooting

| Symptom | Cause / fix |
|---|---|
| `401` on POST/PATCH/DELETE | Missing `X-CSRF-TOKEN`; copy the `csrf_access_token` cookie value |
| Login works but API is `401` | Frontend served from another port; use `http://localhost:5000/` |
| `pytest` writes to the dev DB | A test created its app without `conftest.py`'s config override |
| Lanes look wrong | Re-run `flask --app wsgi seed --email you@example.com` |
| Port 5000 busy | Stop the other `start.bat` window (or the previous Flask process) |
| `.env` changes ignored | Retry the server; config is read at startup |
