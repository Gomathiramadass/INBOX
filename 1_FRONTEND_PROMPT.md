# Prompt 1: Make the InboxPilot frontend API-ready

Paste everything below into your AI coding tool (Claude Code, Cursor, etc.) together with `InboxPilot.html`, `Frontend.md` and `backend.md`.

---

## Role

You are a senior frontend engineer. You are given a finished single-file frontend, `InboxPilot.html` (design name: **Night Flight**). It fakes all data in memory. Your job is to connect it to a real REST API **without changing how it looks or feels**.

## Hard rules

1. **Do not change the visual design, copy, colors, fonts, spacing or animations.** The ASCII Sorting Field, the Approval Gate and the touchdown animation stay exactly as they are.
2. Keep it a **single HTML file** with vanilla JavaScript. No frameworks, no build step.
3. **Demo mode must keep working.** If the API is not reachable, the app behaves exactly as it does today, using the built-in fake data. Show a small, quiet "Demo data" chip in that case.
4. Never store tokens in `localStorage` or JavaScript. Auth is an **httpOnly cookie**. Every request uses `fetch(url, { credentials: "include" })`.
5. Respect `prefers-reduced-motion` and all existing accessibility behavior.
6. AI proposes, the human approves. Nothing is sent or created without the user pressing the existing approve control.

## Add one small API layer

At the top of the script add:

```js
const API_BASE = window.INBOXPILOT_API || "http://localhost:5000/api/v1";
let DEMO = false;                       // flips to true if the API is unreachable
async function api(path, opts = {}) { /* fetch wrapper */ }
```

The wrapper must:

- send JSON, include credentials, and parse JSON
- on `{ "error": { "code", "message" } }` throw an object with that `message`, and show it in the existing toast or inline error style (the `message` is already plain language)
- on network failure set `DEMO = true` and let the caller fall back to the fake data
- on `401` return the user to the sign-in modal
- time out after 15 seconds

## Replace the fake pieces, one at a time

Each piece must work in both modes (API and DEMO).

| Existing frontend piece | Replace with (base `/api/v1`) |
|---|---|
| `login()` / sign in and create account | `POST /auth/login` or `POST /auth/register`, then `GET /auth/me` |
| `ip.user` in `localStorage` | Cookie session. On page load call `GET /auth/me`. If it fails, show the sign-in modal |
| `E` array (emails, five lanes) | `GET /mail?lane=0..4` (response includes lane counts). Keep the lane numbers: 0 urgent, 1 needs reply, 2 fyi, 3 newsletter, 4 low |
| `reclass()` | `POST /mail/<id>/reclassify` with `{category}` |
| Archive and snooze actions | `POST /mail/<id>/archive` (returns `undo_token`), `POST /mail/<id>/snooze`, `POST /mail/undo` |
| `draft()` | `POST /mail/<id>/drafts` with `{style}`. It returns `202` and a draft id. **Poll** `GET /drafts/<id>` every 800 ms until `status` is not `generating`. Keep the existing typing or loading animation while polling |
| Editing a draft | `PATCH /drafts/<id>` (debounced 600 ms) |
| `send()` and the 8 second undo | `POST /drafts/<id>/send` returns `{undo_token, send_at}`. **Drive the countdown from `send_at`, not a local timer.** Undo calls `POST /drafts/<id>/undo`. If the server says the window closed, show a clear message |
| `TK` array (tasks) | `GET /tasks`, `POST /tasks`, `PATCH /tasks/<id>`, `POST /tasks/<id>/accept`, `DELETE /tasks/<id>` |
| `SLOTS` (scheduling) | `POST /mail/<id>/slots`, then `POST /slots/<id>/send-options` and `POST /slots/<id>/confirm`. Show both time zones as the UI already does |
| `live()` fake new mail ("Priya Nair") | `new EventSource(API_BASE + "/mail/stream", { withCredentials: true })`. Keep the existing arrival animation. In DEMO mode keep the fake timer |
| Insights numbers | `GET /insights?range=7` and `30` |
| Digest screen | `GET /digest` |
| Settings switches (access level, learning, retention, reduce motion) | `GET /settings`, `PATCH /settings` on change |
| Activity log | `GET /activity` |
| Export, disconnect, delete data | `POST /settings/export`, `DELETE /accounts/<id>`, `DELETE /settings/data` with `{confirm_email}` |

`ip.opts` (purely visual preferences such as reduced motion) may stay in `localStorage`, but keep `reduce_motion` in sync with the server setting when signed in.

## States you must add (quietly, in the existing style)

- Loading skeleton for the inbox list and thread view
- Empty state per lane
- Inline error with a "Try again" action for failed loads
- Disabled approve button while a request is in flight
- When `access_level` is `read_only` or `read_draft`, show the Send control as locked with the reason ("Sending is off. Change access in Settings."). The server enforces this too (it returns `403`), but the UI must not offer it

## Do not

- Do not add analytics, trackers or third-party scripts.
- Do not render email content as HTML. Insert it with `textContent`.
- Do not remove the demo data.

## Deliverables

1. The updated `InboxPilot.html`.
2. A short `CHANGES.md` listing each replaced function and the endpoint it now calls.
3. A manual test checklist: sign in, switch lanes, reclassify, draft, edit, send, undo inside 8 seconds, undo after 8 seconds, task accept, new mail arrival, settings change, API offline (demo mode).

Work through the table top to bottom and show a short diff summary after each row.
