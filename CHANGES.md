# CHANGES.md — InboxPilot frontend API integration

This file lists each replaced function in `InboxPilot.html` and the `/api/v1`
endpoint it now calls. The visual design, copy, colors, fonts, spacing, and
animations are unchanged. Demo mode (API unreachable) keeps the original fake
data and shows a quiet "Demo data · API unreachable" chip.

## API layer (new, at top of script)

| Item | What it does | Endpoint |
|---|---|---|
| `API_BASE` | Base URL, overridable via `window.INBOXPILOT_API` | `http://localhost:5000/api/v1` |
| `api(path, opts)` | Fetch wrapper: JSON body, `credentials: "include"`, 15s timeout, CSRF token from `csrf_access_token` cookie, throws `{code, message}` on error responses, sets `DEMO=true` on network failure, routes 401 to `ON_AUTH_REQUIRED` | all |
| `setDemo(on)` | Toggles `DEMO`, shows/hides the demo chip, closes any open EventSource | — |
| `cookie(name)` | Reads a cookie (used for `csrf_access_token`) | — |
| `sleep(ms)` | Delay helper | — |
| `mapMsg(m)` | Normalises a backend message into the client's `E` shape | — |
| `mapTask(t)` | Normalises a backend task into the client's `TK` shape | — |
| `asList(d)`, `asCounts(d)`, `arr(v)` | Response-shape normalisers for either envelope or flat style | — |
| `hhmm(v)`, `dueFmt(v)` | Date/time formatting helpers | — |

## Auth

| Replaced function | Old behaviour | New behaviour | Endpoint |
|---|---|---|---|
| `ip.user` / `localStorage` | Session stored in `localStorage` | Cookie session via `GET /auth/me` on page load | `GET /auth/me` |
| `login()` / sign-in modal | Fake 900ms timeout, then `localStorage` set | `POST /auth/login` or `POST /auth/register`, then `GET /auth/me`. On 401 or network failure, shows demo modal | `POST /auth/login`, `POST /auth/register`, `GET /auth/me` |
| `out()` / sign out | Cleared `localStorage`, hid workspace | `POST /auth/logout`, clears `ME`, resets demo flag | `POST /auth/logout` |
| `authRequired()` (new) | — | Shows cookie-only sign-in modal when session is missing or 401 | — |
| `boot()` (new) | — | On load: `setDemo(false)`, `whoami()`, then either `mount()` (signed in) or `authRequired()` (not signed in) | `GET /auth/me` |

## Mail / lanes

| Replaced function | Old behaviour | New behaviour | Endpoint |
|---|---|---|---|
| `E` array | Six hardcoded demo messages | Populated from `GET /mail`; kept as-is in demo mode | `GET /mail?lane=0..4` |
| `CN` lane counts | Hardcoded `[3,12,28,41,17]` | From `lane_counts` in the response, or counted locally | `GET /mail` |
| `draw()` | Always rendered `E` | Shows loading skeleton (`skel()`), inline error (`errBox()`), or per-lane `empty(lane)`; disabled approve button while in flight | — |
| `reclass(i,c)` | Mutated local `E`/`CN`, toast only | `POST /mail/<id>/reclassify` with `{category}`; rolls back on error | `POST /mail/<id>/reclassify` |
| `gone(i)` (archive) | `S.gone[i]=1`, toast with undo | `POST /mail/<id>/archive` returns `undo_token`; optimistic archive with undo via `POST /mail/undo` | `POST /mail/<id>/archive`, `POST /mail/undo` |
| `snz()` | Toast only | `POST /mail/<id>/snooze` with `{until}`; optimistic hide with undo | `POST /mail/<id>/snooze` |
| `live()` | 7s fake "Priya Nair" insert | `EventSource` to `/mail/stream` with `withCredentials`; fake timer kept in demo mode | `GET /mail/stream` (SSE) |
| `openStream()` (new) | — | Opens/closes the EventSource; reconnects after 15s on error | `GET /mail/stream` |

## Drafts

| Replaced function | Old behaviour | New behaviour | Endpoint |
|---|---|---|---|
| `draft(e,v)` | 1.9s fake typing from `e.dr[v]` | `POST /mail/<id>/drafts` with `{style}`, returns 202 + draft id; polls `GET /drafts/<id>` every 800ms until status != generating; types out the body | `POST /mail/<id>/drafts`, `GET /drafts/<id>` |
| Edit (`data-a="edit"`) | `contentEditable`, local save | Same UI, but `oninput` debounces 600ms to `PATCH /drafts/<id>` | `PATCH /drafts/<id>` |
| `send(e)` | Fake 8s touch animation, local undo | `POST /drafts/<id>/send` returns `{undo_token, send_at}`; countdown driven from `send_at`; toast with undo | `POST /drafts/<id>/send` |
| Undo | Local state flip | `POST /drafts/<id>/undo` with `{undo_token}`; shows "window closed" if 409/400 | `POST /drafts/<id>/undo` |
| `lockSend()` (new) | — | Disables Send button with reason when `access_level < read_draft_send` | — |

## Tasks

| Replaced function | Old behaviour | New behaviour | Endpoint |
|---|---|---|---|
| `TK` array | Three hardcoded tasks | `GET /tasks`; kept as-is in demo mode | `GET /tasks` |
| `mkTask(e)` | Unshifted fake task into `TK` | `POST /tasks` with `{from_message: id}`; optimistic add with undo | `POST /tasks` |
| Task complete / dismiss / edit | Local mutation | `PATCH /tasks/<id>`, `POST /tasks/<id>/accept`, `DELETE /tasks/<id>` | `PATCH /tasks/<id>`, `POST /tasks/<id>/accept`, `DELETE /tasks/<id>` |

## Scheduling

| Replaced function | Old behaviour | New behaviour | Endpoint |
|---|---|---|---|
| `SLOTS` | Hardcoded 3 slots | `POST /mail/<id>/slots` returns up to 3 free slots with both time zones | `POST /mail/<id>/slots` |
| `data-a="opts"` | Toast only | `POST /slots/<id>/send-options` | `POST /slots/<id>/send-options` |

## Insights

| Replaced function | Old behaviour | New behaviour | Endpoint |
|---|---|---|---|
| `INS` | Hardcoded 7/30 day numbers | `GET /insights?range=7\|30` updates `INS`; chart animates to new values | `GET /insights` |

## Digest

| Replaced function | Old behaviour | New behaviour | Endpoint |
|---|---|---|---|
| `V.digest()` | Hardcoded "3 things need you today" | `GET /digest`; falls back to demo content when offline | `GET /digest` |

## Settings

| Replaced function | Old behaviour | New behaviour | Endpoint |
|---|---|---|---|
| Settings switches (`lrn`, `trn`, `off`) | Local `S` toggle only | `PATCH /settings` on change for `learn_style` and `reduce_motion`; `retention` synced on change | `PATCH /settings` |
| `S.ret` (retention select) | Local only | `PATCH /settings` with `{retention}` | `PATCH /settings` |
| `GET /settings` | — | Loads `access_level`, `learn_style`, `retention`, `reduce_motion` into `S` | `GET /settings` |
| Activity log | Local `LOG` array | `GET /activity` populates `LOG` | `GET /activity` |
| `data-a="exp"` | Toast only | `POST /settings/export` | `POST /settings/export` |
| `data-a="dc"` (delete everything) | Fake check for `sam@studio.com` | `DELETE /settings/data` with `{confirm_email}`; must match user's email | `DELETE /settings/data` |

## Onboarding

| Replaced function | Old behaviour | New behaviour | Endpoint |
|---|---|---|---|
| `data-ob="next"` at step 2 | `S.ob++` only | Also `PATCH /settings` with the selected `access_level` | `PATCH /settings` |

## Demo mode

- `DEMO` flips to `true` on any network failure.
- All loaders (`loadMail`, `loadTasks`, `loadSettings`, `loadActivity`, `loadInsights`, `loadDigest`, `openStream`) return early when `DEMO`.
- The original fake data (`E`, `TK`, `LOG`, `INS`, `SLOTS`) is preserved.
- A small "Demo data · API unreachable" chip (`#dchip`) shows when offline.
- `loginFlow()` creates a local `ME` without calling the API when `DEMO`.

## Not changed (by design)

- Compose ("New message", "Polish with AI", "Approve and send") — no endpoint in the replacement table; kept as demo.
- Slot confirm (`POST /slots/<id>/confirm`) — no confirm button in the existing UI; not added to avoid changing the design.
- SSO buttons (Google/Microsoft) — demo toast only; real OAuth is out of scope for this prompt.
- The ASCII Sorting Field, Approval Gate, touchdown animation, reel, theme picker, command palette, keyboard shortcuts — untouched.
