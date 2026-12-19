# InboxPilot — Project Report

## 1. Project Title

**InboxPilot — AI-Powered Email Triage & Draft Assistant**

*Your inbox, sorted before you open it.*

---

## 2. Project Abstract

**InboxPilot** is an intelligent email management system designed to help users organize, triage, and respond to emails efficiently. It connects to Gmail through OAuth 2.0, automatically categorizes incoming mail into five priority lanes, and generates AI-powered draft replies in the user's tone.

The system is built with a Flask (Python) backend and a lightweight single-page frontend. It emphasizes **user control and privacy** — nothing is sent without explicit approval, and every send includes an 8-second undo window. OAuth tokens are encrypted at rest, and users can export or completely delete their data at any time.

### Core Features
- **Real Gmail Integration** — OAuth 2.0 with read and send permissions
- **Auto-Sync** — Refreshes the inbox periodically (default every 30 seconds)
- **5-Lane Triage** — Automatically sorts mail into Urgent, Needs Reply, FYI, Newsletter, and Low Priority
- **AI Draft Replies** — Generates replies in the user's tone using a mock engine or Gemini
- **Approval-First Sending** — Nothing sends without explicit user confirmation
- **8-Second Undo Window** — Cancel any send within 8 seconds of approval
- **Real-Time Updates** — Server-Sent Events push new mail to open workspaces
- **Persistent Sessions** — 30-day session that survives browser restarts
- **Data Control** — Full export and complete deletion of all user data

---

## 3. Module Description

### A. Frontend Application
A single-page interface containing all user-facing views:

| Module | Description |
|--------|-------------|
| **Inbox View** | Displays received mail in 5 lanes: Urgent ▲, Needs Reply ◆, FYI ●, Newsletter ▤, Low Priority ▫ |
| **Sent View** | Dedicated read-only page for sent mail with its own counter and reader; received lane counts exclude sent mail |
| **Reader View** | Full message view with subject, sender, body, summary, and key asks |
| **Draft Panel** | AI-generated draft with Edit, Regenerate, Shorter, and More Formal options |
| **Settings View** | Access level, retention, profile (name, signature, tone), and connected accounts |
| **Onboarding View** | Guided flow: Connect Gmail → Choose access level → Sync → Approve first draft |
| **Account & Privacy Views** | Privacy Policy, Terms, Export data, Delete all data, and Sign out |

### B. Authentication Module
- User registration and login using secure password hashing (Argon2)
- JWT-based session management with persistent cookies
- Google Single Sign-On via OAuth 2.0
- CSRF protection on all state-changing requests

### C. Accounts & Gmail Integration Module
- Initiates Google OAuth consent for Gmail access
- Exchanges authorization codes for access and refresh tokens
- Encrypts and stores tokens securely
- Lists connected accounts and manages disconnection
- Handles real Gmail sending and send-permission consent, refreshing the Sent count and page after confirmed sends

### D. Mail Management Module
- Lists messages with lane filtering and cursor-based pagination
- Queries received and sent mail separately, with received lane counts excluding sent mail
- Reads full message content with body extraction
- Reclassifies, archives, and snoozes messages
- Supports undo for archive and snooze actions
- Streams new mail to the workspace in real time

### E. Draft & Send Module
- Generates AI draft replies using the configured AI provider
- Supports regenerate, shorten, and formal tone variations
- Queues sends with an 8-second undo window
- Sends approved mail through Gmail and records sent items separately from received mail

### F. Sync Service
- Fetches new messages from Gmail periodically
- Skips already-stored messages using unique message deduplication
- Applies triage rules to assign each message to a priority lane
- Pushes newly synced mail to open workspaces via real-time events

### G. Triage Engine
- Rule-based keyword and pattern classification
- Covers all five lanes with dedicated keyword sets for each priority level

### H. Settings & Data Control Module
- Manages user preferences: access level, retention period, tone, and signature
- Provides full data export
- Supports complete deletion of user data and connected accounts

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

### 4.2 Software Configuration

#### Backend Technologies

| Component | Version | Purpose |
|-----------|---------|---------|
| **Python** | 3.10+ (3.12 used in development) | Runtime environment |
| **Flask** | 3.0.2 | Web framework and REST API |
| **Flask-SQLAlchemy** | 3.1.1 | Database ORM |
| **Flask-Migrate** | 4.1.1 | Database schema migrations |
| **Flask-JWT-Extended** | 4.7.4 | JWT authentication and sessions |
| **Flask-Limiter** | 4.1.1 | API rate limiting |
| **Flask-CORS** | 4.0.0 | Cross-origin resource sharing |
| **Authlib** | 1.9.11 | OAuth 2.0 client integration |
| **Argon2-cffi** | 25.1.0 | Secure password hashing |
| **Requests** | 2.32.3 | HTTP client for external APIs |
| **Pydantic** | 2.13.4 | Data validation |
| **Email-validator** | 2.4.0 | Email address validation |
| **APScheduler** | 3.11.3 | Background job scheduling |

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
| **Gmail API** | Reading and sending emails |
| **Gemini API** (optional) | AI-powered draft generation |
| **Mock AI Engine** (default) | Local draft generation without external AI dependency |

#### Deployment Configuration

| Setting | Value |
|---------|-------|
| **Hosting Platform** | Render.com (free tier) |
| **Build Command** | Install Python dependencies from the backend requirements |
| **Start Command** | Launch the Flask application bound to the assigned port |
| **Database** | SQLite by default, with optional PostgreSQL add-on |
| **Session Duration** | 30 days |
| **Auto-Sync Interval** | 30 seconds (configurable) |
