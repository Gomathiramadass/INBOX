# Manual test checklist — InboxPilot API-ready frontend

Prerequisites:
- API running at `http://localhost:5000/api/v1` (or set `INBOXPILOT_API`).
- Or test demo mode: no API running, or `INBOXPILOT_API=http://localhost:1`.

Open `InboxPilot.html` in a browser. The sign-in modal appears when there is no
cookie session. In demo mode (API offline), sign in with any email + 6+ char
password to enter the workspace with built-in fake data.

## 1. Sign in / register

- [ ] Page load with no API → shows sign-in modal + "Demo data · API unreachable" chip
- [ ] Submit with valid email + 6+ char password (+ name) → workspace opens
- [ ] Submit with invalid email → inline error "Enter a valid email"
- [ ] Submit with short password → inline error "Password needs at least 6 characters"
- [ ] Sign out from workspace avatar menu → returns to landing page, session cleared
- [ ] Reload with a valid cookie session → `GET /auth/me` restores user, workspace opens directly
- [ ] 401 on any API request → sign-in modal reappears

## 2. Switch lanes

- [ ] Click "Urgent", "Needs reply", "FYI", "Newsletter", "Low priority" rail buttons → lane filter applies, lane header updates
- [ ] Click "All" → shows all messages
- [ ] Lane counts in rail buttons match the number of messages in each lane
- [ ] Empty lane shows the per-lane empty state ("You're clear." / "Nothing low priority.")

## 3. Reclassify

- [ ] Click a message's category badge (▲, ◆, ●, ▤, ▫) → message moves to the new lane, lane counts update
- [ ] Toast: "Got it. I will learn from that."
- [ ] Reclassify back and forth → counts remain correct

## 4. Draft reply

- [ ] Open a message → click "Draft reply" (or press `R`)
- [ ] Draft panel shows "Drafting…" with scan-line animation
- [ ] Draft text types out (or appears instantly with reduced motion)
- [ ] "Regenerate", "Shorter", "More formal" buttons produce different text
- [ ] Edit the draft → changes save as you type (debounced 600ms)
- [ ] Draft status: generating → proposed/edited

## 5. Edit draft

- [ ] Click "✎ Edit" on a ready draft → textarea becomes editable
- [ ] Type changes → they persist in the draft body
- [ ] Click away → edits are saved (debounced)

## 6. Send + undo inside 8 seconds

- [ ] Click "Send ▸" on a ready draft → touch animation plays, draft shows "Sent ✓"
- [ ] Toast: "Sent to <name>. Undo (8s)"
- [ ] Click "Undo" within 8 seconds → draft returns to "ready" state, toast: "Send undone. Your draft is back."
- [ ] The countdown is driven by the server's `send_at`, not a local timer

## 7. Undo after 8 seconds

- [ ] Send a draft, wait more than 8 seconds
- [ ] The "Undo" toast no longer offers to undo (or clicking it says "The 8 second window closed. The message was sent.")

## 8. Archive + undo

- [ ] Click "Archive" (or press `E`) on a message → message disappears, toast: "Archived. Undo"
- [ ] Click "Undo" → message returns
- [ ] Archive, wait for undo toast to expire → message stays archived

## 9. Snooze

- [ ] Click "Snooze" (or press `H`) on a message → message disappears, toast: "Snoozed until Monday. Undo"
- [ ] Click undo toast → message returns

## 10. Create task

- [ ] Open a message → click "Create task" (or press `T`)
- [ ] Task appears in the Tasks tab
- [ ] Click "Accept" on a suggested task → task moves to open, toast: "Task added."
- [ ] Click "Dismiss" → task removed
- [ ] Click "Edit" → change the title, press Enter to save

## 11. New mail arrival

- [ ] With the API: `GET /mail/stream` SSE emits a new message → it appears at the top of the inbox with a "fresh" highlight and a toast
- [ ] In demo mode: after ~7 seconds, "Priya Nair" mail arrives with the same animation and toast

## 12. Insights

- [ ] Open the Insights tab → shows hours saved, median reply time, draft acceptance %
- [ ] Click "7 days" / "30 days" → numbers update, bar chart animates

## 13. Digest

- [ ] Open the Digest tab → shows urgent items and today's meetings
- [ ] Click "Start with the urgent one" → navigates to the urgent lane

## 14. Settings

- [ ] Open Settings → shows access level ("Read and draft" by default), retention, switches
- [ ] Change "Learn from my sent mail" → toggle updates, toast: "Setting changed: Learn from my sent mail"
- [ ] Change "Reduce motion" → animations stop, `prefers-reduced-motion` respected
- [ ] Change retention dropdown → selection persists
- [ ] Activity log shows recent actions (or is empty in demo mode)
- [ ] Access level `read_only` or `read_draft` → Send control shows as locked with "Sending is off. Change access in Settings."

## 15. Approval gate (send locked)

- [ ] Set access level to `read_only` → open a draft, the "Send ▸" button is disabled with the reason tooltip
- [ ] Set access level to `read_draft_send` → Send button is enabled

## 16. Export

- [ ] Click "Export my data" → toast: "Export started. A download link will arrive by email."

## 17. Disconnect and delete all

- [ ] Click "Disconnect and delete all" → modal asks for email confirmation
- [ ] Enter wrong email → border turns red, nothing happens
- [ ] Enter correct email (`sam@studio.com` in demo; your email against the API) → everything removed, returns to onboarding, toast: "Everything was removed."

## 18. API offline (demo mode)

- [ ] Stop the API server → chip shows "Demo data · API unreachable"
- [ ] All actions (draft, send, archive, snooze, task, reclassify) work with fake data
- [ ] Sign in with any email + password → workspace opens with demo data
- [ ] Restart the API → chip disappears, app switches to live data on next action

## 19. Accessibility

- [ ] `Tab` moves through all interactive elements
- [ ] `Esc` closes modals and the command palette
- [ ] `⌘K` opens the command palette
- [ ] `J`/`K` navigate messages, `Enter` opens, `R` drafts, `E` archives, `H` snoozes, `T` creates task
- [ ] Screen-reader labels on all buttons (aria-label present)
- [ ] Reduced motion: typing animation and touch animation are instant
