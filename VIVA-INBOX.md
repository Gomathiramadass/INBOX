# InboxPilot — Viva Documentation

## 1. Project Title

**InboxPilot — AI-Powered Email Triage & Draft Assistant**

*Your inbox, sorted before you open it.*

---

## 2. Project Abstract

**InboxPilot** is an intelligent email management system that helps users organize, triage, and respond to email efficiently. It connects to Gmail through OAuth 2.0, automatically sorts incoming mail into five priority lanes, and generates AI-powered draft replies in the user's own tone. Nothing is sent without explicit approval, and every approved send includes an 8-second undo window.

The application uses a Flask (Python) backend with a lightweight, framework-free single-page web client. It emphasizes user control and privacy: OAuth tokens are encrypted at rest, authentication sessions persist for 30 days, and users can export or completely delete their data at any time. Sent mail is stored and displayed separately from received mail, with its own counter and read-only Sent page, so the five received-mail lanes are never inflated by outgoing messages.

### Core Features
- **Real Gmail Integration** — OAuth 2.0 with read and send permissions
- **Auto-Sync** — Refreshes the mailbox periodically (default every 30 seconds)
- **5-Lane Triage** — Automatically sorts received mail into Urgent, Needs Reply, FYI, Newsletter, and Low Priority
- **Separate Sent Page** — Sent messages have an independent count and page and never appear in received lane counts
- **AI Draft Replies** — Generates replies in the user's tone using a local mock engine or Gemini
- **Approval-First Sending** — Nothing sends without explicit user confirmation
- **8-Second Undo Window** — Cancel any approved send within 8 seconds
- **Real-Time Updates** — Server-Sent Events push new mail to open workspaces
- **Persistent Sessions** — 30-day session that survives browser restarts
- **Data Control** — Full export and complete deletion of all user data

---

## 3. Module Description

### A. Frontend Application (Single-Page Web Client)

| Module | Description |
|--------|-------------|
| **Landing & Navigation** | Marketing landing page with working Sign in and Connect Gmail actions; sign-in dialog opens only on user action and supports Escape to close |
| **Inbox View** | Displays received mail in five lanes: Urgent ▲, Needs Reply ◆, FYI ●, Newsletter ▤, Low Priority ▫ |
| **Sent View** | Dedicated read-only page listing only real sent messages, with its own counter and message reader; shows an honest empty state when no sent mail exists |
| **Reader View** | Full message view with subject, sender, body, summary, and key asks |
| **Draft Panel** | AI-generated draft with Edit, Regenerate, Shorter, and More Formal options |
| **Board & Week Views** | Alternative views of triage and scheduling information |
| **Settings View** | Access level, retention, profile (name, signature, tone), connected accounts, and sign out |
| **Onboarding View** | Guided flow: Connect Gmail → Choose access level → Sync → Approve first draft |
| **Account & Privacy Views** | Privacy Policy, Terms, Export data, Delete all data, and Sign out |

### B. Authentication Module
- User registration and login using secure password hashing (Argon2)
- JWT-based session management with persistent cookies and CSRF protection
- Google Single Sign-On via OAuth 2.0
- Invalid-credential responses display a clear inline error without closing or rebuilding the sign-in dialog
- Microsoft and GitHub sign-in options clearly report that they are not available yet instead of simulating a login

### C. Accounts & Gmail Integration Module
- Initiates Google OAuth consent for Gmail read and send access
- Exchanges authorization codes for access and refresh tokens
- Encrypts and stores tokens securely
- Lists connected accounts and manages disconnection
- Handles real Gmail sending and send-permission consent
- Automatically recovers or flags accounts that need reconnection

### D. Mail Management Module
- Lists received mail with lane filtering and cursor-based pagination
- Supports a direction filter so received mail and sent mail are queried separately
- Returns lane counts for received mail only and a separate sent-mail count
- Reads full message content with body extraction
- Reclassifies, archives, and snoozes messages, with undo support
- Streams new mail to the workspace in real time

### E. Draft & Send Module
- Generates AI draft replies using the configured AI provider
- Supports regenerate, shorten, and formal tone variations
- Validates drafts for banned phrases, placeholders, and unsupported claims
- Queues sends with an 8-second undo window
- Sends approved mail through Gmail
- Creates a sent record only after Gmail confirms the send; the Sent page refreshes after successful sends
- Requests Google send permission when missing and resumes a pending send after consent

### F. Sync Service
- Fetches new messages from Gmail periodically
- Skips already-stored messages using deduplication on provider message ID and account
- Applies triage rules to assign each received message to a priority lane
- Pushes newly synced mail to open workspaces via real-time events
- Retries accounts marked for reconnection without corrupting valid connections

### G. Triage Engine
- Rule-based keyword and pattern classification covering all five lanes
- Learned-rule adjustments from user corrections
- AI-assisted triage with deterministic fallback when the AI provider is unavailable

### H. Settings & Data Control Module
- Manages user preferences: access level, retention period, tone, and signature
- Provides full data export
- Supports complete deletion of user data, connected accounts, and related records, with automatic sign-out

---

## 4. Hardware and Software Configuration

### 4.1 Hardware Requirements (Development / Testing)

| Component | Minimum Specification | Recommended |
|-----------|----------------------|-------------|
| **Processor** | Intel Core i3 or equivalent | Intel Core i5/i7 or AMD Ryzen 5/7 |
| **RAM** | 4 GB | 8 GB or more |
| **Storage** | 10 GB free space | 20 GB SSD |
| **Operating System** | Windows 10/11, macOS, or Linux | Windows 11, macOS, or Linux |
| **Network** | Broadband internet connection | Broadband internet (for Gmail API access) |
| **Display** | 1280 × 720 desktop or 390 px mobile width | 1440 × 900 desktop or modern mobile device |

### 4.2 Software Configuration

#### Backend Technologies

| Component | Version | Purpose |
|-----------|---------|---------|
| **Python** | 3.10+ (3.12 used in development) | Runtime |
| **Flask** | 3.0.2 | Web framework and REST API |
| **Flask-SQLAlchemy** | 3.1.1 | Database ORM |
| **Flask-Migrate** | 4.1.0 | Database schema migrations |
| **Flask-JWT-Extended** | 4.7.4 | JWT authentication and sessions |
| **Flask-Limiter** | 4.1.1 | API rate limiting |
| **Flask-CORS** | 4.0.0 | Cross-origin resource sharing |
| **Authlib** | 1.9.11 | OAuth 2.0 client integration |
| **Argon2-cffi** | 25.1.0 | Secure password hashing |
| **Cryptography** | 45.0.1 | OAuth token encryption at rest |
| **Pydantic** | 2.13.4 | Data validation |
| **Email-validator** | 2.4.0 | Email address validation |
| **APScheduler** | 3.11.3 | Background job scheduling |
| **Requests** | 2.32.3 | HTTP client for external APIs |

#### Frontend Technologies

| Component | Requirement |
|-----------|-------------|
| **Markup & Styling** | HTML5 and CSS3 |
| **Scripting** | Vanilla JavaScript (no framework dependency) |
| **Browser Support** | Latest Chrome, Edge, Firefox, or Safari |
| **Plugins** | None required |

#### Database

| Component | Purpose |
|-----------|---------|
| **SQLite** (development) | Stores users, accounts, messages, drafts, threads, and settings |
| **PostgreSQL** (production, optional) | Persistent production database on cloud hosting |

#### External Services & APIs

| Service | Purpose |
|---------|---------|
| **Google OAuth 2.0** | User sign-in and permission grants |
| **Gmail API** | Reading and sending email |
| **Gemini API** (optional) | AI-powered draft generation |
| **Mock AI Engine** (default) | Local draft generation without external AI dependency |

#### Deployment Configuration

| Setting | Value |
|---------|-------|
| **Hosting Platform** | Render.com (free tier) |
| **Build Command** | Install Python dependencies from the project requirements |
| **Start Command** | Launch the Flask application bound to the assigned port |
| **Database** | SQLite by default, with optional PostgreSQL add-on |
| **Schema Updates** | Applied automatically at application startup; no paid shell access required |
| **Session Duration** | 30 days |
| **Auto-Sync Interval** | 30 seconds (configurable) |
| **Sign-In Callback** | `https://inbox-9njq.onrender.com/api/v1/accounts/callback/google` (registered in Google Cloud Console) |

---

## 5. System Architecture

```
┌─────────────────────────────────────────────────────────────────┐
│                 FRONTEND (Single-Page Web Client)                │
│  ├─ Landing Page (Sign in / Connect Gmail)                       │
│  ├─ Inbox View (5 received-mail lanes + Sent counter)            │
│  ├─ Sent View (separate read-only list and reader)               │
│  ├─ Reader View (full message + draft panel)                     │
│  ├─ Draft Panel (AI draft, edit, regenerate, shorter, formal)    │
│  ├─ Board / Week / Digest / Insights / Tasks views               │
│  ├─ Settings (access level, retention, profile, accounts)        │
│  └─ Onboarding (Connect Gmail → Access → Sync → Approve draft)   │
└─────────────────────────────────────────────────────────────────┘
                              │ HTTPS / REST + SSE
┌─────────────────────────────────────────────────────────────┐
│                   BACKEND (Flask / Python)                  │
│  Auth Blueprint      → Register / Login / Logout / OAuth    │
│  Accounts Blueprint  → Gmail OAuth, Sync, Account mgmt      │
│  Drafts Blueprint    → Generate, Edit, Send, Undo drafts    │
│  Mail Blueprint      → List, Read, Reclassify, Archive,     │
│                        Snooze, Undo, Stream, Sent filter    │
│  Settings Blueprint  → Settings, Export, Delete all data    │
│  Sync Service        → Gmail API polling, deduplication      │
│  Draft Service       → AI draft generation (Mock / Gemini)  │
└─────────────────────────────────────────────────────────────┘
                            │ OAuth 2.0
┌─────────────────────────────────────────────────────────────┐
│                    EXTERNAL SERVICES                        │
│  - Google OAuth 2.0 (gmail.readonly + gmail.send)           │
│  - Gmail API (messages.list, messages.get, messages.send)    │
│  - Mock AI / Gemini API (draft generation)                  │
└─────────────────────────────────────────────────────────────┘
```

---

## 6. Tech Stack

| Layer | Technology | Purpose |
|-------|-----------|---------|
| **Frontend** | HTML5, CSS3, Vanilla JavaScript | Single-page client, no framework dependencies |
| **Backend** | Flask (Python 3.12) | REST API, OAuth, sync scheduler |
| **Database** | SQLite (PostgreSQL optional) | Users, accounts, messages, drafts, settings, tasks |
| **Auth** | Flask-JWT-Extended | JWT access cookies, CSRF protection |
| **OAuth** | Authlib / Google OAuth 2.0 | Gmail read and send scopes |
| **AI** | Mock AI (local) / Gemini API | Draft generation, tone variations, triage assistance |
| **Scheduler** | APScheduler | Auto-sync every 30 seconds and background jobs |
| **Deployment** | Render.com | Web service with optional PostgreSQL |

---

## 7. API Endpoints

### Auth Blueprint
| Method | Endpoint | Description | Auth |
|--------|----------|-------------|------|
| POST | `/api/v1/auth/register` | Register new user | No |
| POST | `/api/v1/auth/login` | Login user | No |
| POST | `/api/v1/auth/logout` | Logout user | Yes |
| GET | `/api/v1/auth/me` | Get current user | Yes |
| GET | `/api/v1/auth/oauth/google` | Start Google SSO / OAuth | No |

### Accounts (Gmail)
| Method | Endpoint | Description |
|--------|----------|-------------|
| GET | `/api/v1/accounts/connect/google` | Get Google consent URL |
| GET | `/api/v1/accounts/callback/google` | OAuth callback |
| GET | `/api/v1/accounts` | List connected accounts |
| POST | `/api/v1/accounts/<id>/sync` | Trigger Gmail sync |
| GET | `/api/v1/jobs/<job_id>` | Check background job status |
| DELETE | `/api/v1/accounts/<id>` | Remove connected account |

### Mail
| Method | Endpoint | Description |
|--------|----------|-------------|
| GET | `/api/v1/mail` | List messages; supports lane filter, `direction` (`received` default, `sent`, `all`), cursor pagination |
| GET | `/api/v1/mail/<id>` | Get full message |
| POST | `/api/v1/mail/<id>/reclassify` | Change lane |
| POST | `/api/v1/mail/<id>/archive` | Archive message |
| POST | `/api/v1/mail/<id>/snooze` | Snooze message |
| POST | `/api/v1/mail/undo` | Undo archive/snooze |
| GET | `/api/v1/mail/stream` | SSE stream for new mail |

### Drafts
| Method | Endpoint | Description |
|--------|----------|-------------|
| POST | `/api/v1/mail/<id>/drafts` | Generate AI draft |
| GET | `/api/v1/drafts/<id>` | Get draft details |
| PATCH | `/api/v1/drafts/<id>` | Edit draft body |
| POST | `/api/v1/drafts/<id>/send` | Queue draft send (8-second undo) |
| POST | `/api/v1/drafts/<id>/undo` | Cancel queued send |
| POST | `/api/v1/messages/send` | Send a new message |

### Settings
| Method | Endpoint | Description |
|--------|----------|-------------|
| GET / PATCH | `/api/v1/settings` | Read or update user settings |
| GET | `/api/v1/settings/export` | Export all user data |
| POST | `/api/v1/settings/delete-data` | Delete all user data and sign out |

---

## 8. Authentication & OAuth Flow

```
1. User clicks "Sign in" or "Connect Gmail"
2. Frontend calls the Google OAuth start endpoint
3. Backend creates a one-time OAuth state and redirects to Google consent
4. User approves gmail.readonly + gmail.send scopes
5. Google redirects to the backend OAuth callback with code and state
6. Backend validates state, exchanges code for access and refresh tokens
7. Backend encrypts tokens and stores the connected account
8. Backend issues an HttpOnly JWT access cookie and a non-HttpOnly session hint
9. Frontend opens the workspace and resumes any pending send if requested
```

**Key Security Points:**
- OAuth tokens are encrypted at rest
- JWT access cookie is HttpOnly, SameSite=Lax, and persistent for 30 days
- A non-HttpOnly session hint supports the UI without exposing credentials
- CSRF protection is applied to all mutating requests
- Login errors are shown inline without resetting the form
- Unsupported sign-in providers report "not available yet" honestly

---

## 9. Gmail Sync Flow

```
1. User connects Gmail or triggers "Sync now"
2. Backend creates a sync job scoped to the requesting user
3. Background worker runs the sync job
4. Sync calls the Gmail API to list messages
5. For each unseen message ID:
   - Fetch the full message via Gmail API
   - Store it as a received Message
   - Run triage rules to assign a lane (0–4)
6. SSE pushes a new-mail event to open workspaces
7. Automatic sync repeats every 30 seconds
```

**Deduplication:** By provider message ID plus account, so the same Gmail message is never stored twice.

**Direction Field:**
- Messages fetched from Gmail are stored with direction `received`
- Messages created after a successful Gmail send are stored with direction `sent`
- Received lane counts and the five inbox lanes consider only direction `received`
- The Sent page and sent counter consider only direction `sent`

**Resilience:** Transient refresh failures keep the account connected; only a genuine authorization revocation marks it for reconnection, and retries can restore it automatically.

---

## 10. Draft & Send Flow

```
1. User opens a message and requests an AI draft
2. Backend asks the AI provider (mock or Gemini) to generate a reply
3. Draft is validated by the draft guard (banned phrases, placeholders, length)
4. User may edit, regenerate, shorten, or make the draft more formal
5. User approves "Send"
6. A pending send is queued with an 8-second undo window
7. User may undo during the window
8. After 8 seconds, the worker sends the reply through Gmail
9. Only after Gmail confirms success is a sent Message record created
10. The Sent count and Sent page refresh; draft status becomes "sent"
```

**Missing Send Permission:** If the connected account lacks Gmail send permission, the app asks for that consent and resumes the pending send after reconnection within a short validity window.

**Failure Handling:** If Gmail sending fails, the app does not record the message as sent and does not show a false success.

---

## 11. Database Schema (Key Tables)

| Table | Key Columns |
|-------|-------------|
| `users` | id, email, name, password_hash, is_active |
| `settings` | user_id, access_level, retention, active_account_id, knowledge_profile |
| `accounts` | id, user_id, email, encrypted tokens, scopes, status, auto_sync |
| `messages` | id, thread_id, user_id, account_id, provider_message_id, subject, from_email, body_text, category, direction, archived, snoozed_until, received_at |
| `drafts` | id, message_id, user_id, body, status, placeholders, warnings, assumptions |
| `pending_sends` | id, draft_id, send_at, cancelled |
| `outbox` | id, user_id, draft_id, to, subject, body |
| `threads` | id, account_id, subject, last_message_at |
| `labels` / `corrected_mail` | user corrections used for triage learning |
| `tasks` / `calendar_events` / `reminders` | Productivity features and follow-up tracking |
| `activity_log` | User-visible activity history |

**Schema Evolution:** The `direction` column on messages defaults to `received`, and startup checks automatically apply the schema update when needed, including on hosting plans without shell access.

---

## 12. Why Sent Mail Is Separate

- The five inbox lanes represent **received** mail only.
- Sent messages have their own `📤 Sent` counter in the navigation rail.
- Selecting Sent loads only sent messages through the direction filter and renders a dedicated list and reader.
- No demo or offline mode invents sent messages; when no real sent mail exists, the page shows an honest empty state.
- After a real send succeeds, the Sent view reloads so the new message appears immediately.

---

## 13. Deployment Overview

- **Hosting:** Render.com free web service.
- **Source:** GitHub repository; pushes to the main branch trigger automatic redeploys.
- **Build:** Installs Python dependencies from the project requirements.
- **Start:** Serves the Flask application bound to the port assigned by the platform.
- **Configuration:** Secrets and provider credentials are managed through the hosting platform's secure settings and the provider consoles.
- **Schema changes:** Applied automatically during startup; no paid shell is required.
- **Persistence:** The default SQLite database on a free instance is not durable across redeploys; attaching a managed PostgreSQL database provides durable storage.
- **Google OAuth:** The deployed callback URL must be registered in Google Cloud Console, and the Google OAuth app must have the test users added or be published for external use.

---

## 14. Viva Questions & Answers

### Q1: What is InboxPilot?
**A:** InboxPilot is an AI-powered email triage and draft assistant that connects to Gmail, automatically sorts received mail into five lanes, generates AI-powered draft replies in the user's tone, and requires explicit approval before sending.

### Q2: How does Google OAuth work?
**A:** The app uses the Google OAuth 2.0 authorization-code flow with `gmail.readonly` and `gmail.send` scopes. After the user approves access, tokens are encrypted at rest and stored with the connected account. A one-time state value protects the callback from forgery.

### Q3: How does sync work?
**A:** A background scheduler syncs with Gmail every 30 seconds. New messages are fetched, deduplicated by provider message ID and account, stored as received mail, triaged into lanes, and pushed to open workspaces via Server-Sent Events.

### Q4: How does sending work?
**A:** Once the user approves a draft or new message, an 8-second undo window begins. If not cancelled, the message is sent through the Gmail API. Only a confirmed send creates a sent record, updates the Sent counter, and refreshes the Sent page.

### Q5: What is the difference between access levels?
| Access Level | Can Read | Can Draft | Can Send |
|--------------|----------|-----------|----------|
| `read_only` | Yes | No | No |
| `read_draft` | Yes | Yes | No |
| `read_draft_send` | Yes | Yes | Yes |

### Q6: How is data security handled?
- OAuth tokens are encrypted at rest.
- JWT access cookies are HttpOnly, SameSite=Lax, and persistent for 30 days.
- CSRF protection is applied to all mutating requests.
- Users can delete all their data and connected accounts from Settings, which also signs them out.

### Q7: How is sent mail separated from received mail?
**A:** Each message has a direction value of `received` or `sent`. The inbox lanes and lane counts query only received mail. The Sent counter and the Sent page query only sent mail. Sending a message never increments a received lane count.

### Q8: Why does the Sent page ever look empty?
**A:** Because InboxPilot shows only real sent mail. If no message has been sent successfully from the app yet, the Sent page displays an honest empty state and the counter shows zero.

### Q9: What happens if I delete my account data?
**A:** Deleting all data removes messages, drafts, tasks, labels, learned rules, activity logs, connected accounts, settings, and the user record, and clears the sign-in session.

### Q10: What happens during deployment when the schema changes?
**A:** The application checks the database schema at startup and applies required additive updates automatically. This allows free hosting tiers without shell access to stay compatible.

### Q11: What if Google says "access_denied" during sign-in?
**A:** The Google OAuth application is likely in testing mode and the signing-in account has not been added as a test user. Add the account in Google Cloud Console, or publish the OAuth app. Also confirm the registered callback URL exactly matches the deployed callback route.

### Q12: What is the tech stack?
**A:** Frontend: HTML5, CSS3, and vanilla JavaScript. Backend: Flask (Python 3.12). Database: SQLite with optional PostgreSQL. Auth: Flask-JWT-Extended and Authlib with Google OAuth. AI: mock engine or Gemini API. Scheduling: APScheduler. Deployment: Render.com.

---

## 15. Testing Summary

| Area | Result |
|------|--------|
| Backend automated test suite | All tests passing |
| Login error handling (wrong password shows inline error; dialog stays usable) | Verified |
| Cold landing page (no automatic sign-in overlay; buttons clickable) | Verified |
| Escape key and focus behavior in sign-in dialog | Verified |
| Desktop Sent view (own counter, real sent message, reader) | Verified |
| Received lane counts exclude sent mail | Verified |
| Mobile 390 px layout (login card fits, top bar and page have no horizontal overflow) | Verified |
| Microsoft / GitHub sign-in options show honest "not available yet" message | Verified |
| Real Gmail send / receive | Requires Google OAuth test-user or published-app setup and valid Gmail authorization |

---

## 16. Troubleshooting

| Issue | Guidance |
|-------|----------|
| Google sign-in shows access denied | Add the account as an OAuth test user or publish the Google OAuth app |
| Mail does not sync | Reconnect Gmail from Settings and confirm read permission was granted |
| Send action asks for consent | Approve the Gmail send permission; the pending message resumes after connection |
| Data resets after redeploy | Attach a managed PostgreSQL database for durable production storage |
| Sign-in page looks stuck | Check that JavaScript is enabled and reload; the dialog closes with Escape or an outside click |

---

## 17. Conclusion

InboxPilot combines real Gmail OAuth integration, five-lane triage, AI-assisted drafting, approval-first sending with undo, real-time sync, and complete data control in a responsive single-page application. Sent and received mail are kept separate end to end, and every success state reflects a real backend result. The system is deployed on Render.com and backed by an automated test suite covering authentication, mail isolation, triage, sending, and frontend safeguards.

**Key Features:**
- Real Gmail OAuth integration (read + send)
- Five-lane automatic triage for received mail
- Dedicated Sent page with independent counter
- AI-powered draft replies
- 8-second undo window for sends
- Real-time sync via SSE
- Persistent 30-day sessions
- Data export and complete deletion
- Automated schema updates suitable for free-tier hosting

---

**End of Documentation**
