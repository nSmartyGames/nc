# Yoga Subscriber Management System

## Project Overview
A web-based subscriber management system for yoga and related courses, hosted on nicolaecatrina.com WordPress server, with Airtable as the backend database.

## Architecture
- **Frontend**: Static HTML files hosted on nicolaecatrina.com
- **Backend**: PHP proxy (airtable-proxy.php) on same server, relays requests to Airtable API
- **Database**: Airtable base "NC" (appSIg5wDCS1LQ52p)

## Local Project Files
All files live in the project root:
- `yoga.html` — Admin subscriber table
- `student.html` — Student portal with login
- `airtable-proxy.php` — PHP proxy to Airtable
- `update.sh` — FTP deploy script (port 21, curl): `bash update.sh <filename>`
- `watch-deploy.sh` — Auto-deploy watcher (monitors yoga.html, student.html, airtable-proxy.php)
- `disable.sh` — Maintenance mode ON: FTP uploads maintenance.html over all app files + disabled proxy
- `restore.sh` — Maintenance mode OFF: re-deploys real student.html + airtable-proxy.php
- `maintenance.html` — Self-contained maintenance page (no external resources); deployed by disable.sh
- `_disabled-proxy.php` — Returns 503 for all requests; deployed as airtable-proxy.php by disable.sh
- `.deploy.prod.env` — SSH credentials (never commit)
- `NicolaeCatrina.code-workspace` — VS Code workspace file
- `monthly_transition.py` — monthly subscription transition (see "Monthly Transition" below); server copy in `app/`
- `com.nc.monthly-transition.plist.example` — LaunchAgent template for the scheduled run
- `backups/` — local transition backups with names and emails: **never commit**

## Deploy
```bash
bash update.sh yoga.html
bash update.sh airtable-proxy.php
bash update.sh student.html
bash update.sh monthly_transition.py
```
Always deploy `yoga.html` after any modification to it.
Uploads via FTP (port 21, curl) to `public_html/app/` on nicolaecatrina.com and auto-refreshes matching Chrome tabs (Mac only). SSH port 65222 is blocked — use FTP only.

## Server Path
Files live at: `nicolaecatrina.com/public_html/app/`
- Admin page URL: `https://nicolaecatrina.com/app/yoga.html`
- Student portal URL: `https://nicolaecatrina.com/app/student.html`
- Proxy URL: `https://nicolaecatrina.com/app/airtable-proxy.php`

## Airtable Structure

### Base: NC (appSIg5wDCS1LQ52p)

### Table: Courses (tblnVo1XVBMhUmA4h)
| Field | ID | Type |
|-------|------|------|
| id (primary) | fldQ7kSY1KZ2bTska | singleLineText |
| label | fldqdzbMbgMf4fVU4 | singleLineText |
| groups | fld4OYOz8TD70oFjP | singleLineText |

Courses: YTT-M1 (groups: All,G6,G7,G8), YTT-M2 (groups: All,G4), YTT-M3 (groups: All,G1,G2), I Ching (groups: All), AL (groups: All,G4), TTY-M3 (groups: All,G1 — English-language track "Tibetan Tantric Yoga module 3", separate from YTT-M3)

### Table: Students (tblrZi26rAsAHDI4z)
| Field | ID | Type |
|-------|------|------|
| email (primary) | fldTKQVFs3vrMrwWA | email |
| name | fld4Lx0LL4sfYOyy7 | singleLineText |
| note | fld03gdtFjOIkn7wB | multilineText |
| subscriptions | fldUvZSA5jTlsLQFH | multilineText (JSON) |
| login_code | fldl4zBz2wxOtsBkR | singleLineText |

#### subscriptions field format (JSON string):
```json
{"YTT-M1": {"next": "P", "curr": "F", "G": "6"}}
```
Values: "" (empty/unpaid), "P" (paid), "F" (full/prepaid), "G" (free/gratis), "S" (stop)
`G` key inside each course entry = group number string, e.g. "6" for G6.

Numeric suffix on status = prepaid session count, e.g. `P3` = paid for 3 months.

#### Month transition logic (doTransition in yoga.html):
For each student, each course: `curr ← next`, then new `next` determined by the NEW `curr` (= old `next`):
- `S` → `next = 'S'` (stay stopped)
- `F` with no counter → `next = 'F'` (forever subscription, never expires)
- counter > 1 → `next = letter + (counter - 1)` (decrement)
- counter = 1 → `next = ''`, clear student note (last prepaid used)
- anything else → `next = ''`

### Table: Sessions (tblCkiOttKop525yY)
| Field | ID | Type |
|-------|------|------|
| id (primary) | fldfJXk0duawFD6mR | singleLineText |
| session | fldgtWrqar4zhAZYJ | singleLineText |
| link | fldp8IWdYZVQFQlWN | url |

Session id format: "YTT-M1-G6", "YTT-M2-G4", etc. Format: courseId-groupId.

### Old tables (can be deleted):
- Courses_old (tblJuOWIKnuAfQqGy)
- Students_old (tbluzsgo3RhqSpAbR)

## Proxy Endpoints (airtable-proxy.php)
- `GET ?action=courses` — list all courses
- `GET ?action=students` — list all students (all fields, paginated)
- `POST ?action=update&id=recXXX` — update student record (body: field values)
- `POST ?action=create` — create new student (body: field values)
- `GET ?action=sessions` — list all sessions
- `POST ?action=login` — login with 5-digit code (body: {"code":"12345"})
- `POST ?action=sendcode` — send login code to email (body: {"email":"..."})
- `GET ?action=vimeo&course=YTT-M1&from=50&to=53` — fetch Vimeo video links from folder matching course name
- `POST ?action=vimeo_play` — set fresh password on Vimeo video, return embed code (body: {"url":"..."})
- `GET ?action=sessions_clear&id=YTT-M1-G6` — delete all sessions for a group
- `POST ?action=sessions_upsert` — upsert session records (body: {"sessions":[{id,session,link}]})
- `POST ?action=orders_scan` — read-only scan of unread WooCommerce orders (body: {"days":2}); parses name/email/course/group/total/nota + Airtable dup-check; `OP_READONLY`+`FT_PEEK`, never marks read
- `POST ?action=orders_mark` — mark order emails + matching NETOPIA `Plată înregistrată` confirmations read (body: {"names":[...], "mark_failed":true}); `mark_failed` also clears `Comandă eșuată`/`Failed order`
- `POST ?action=upsert_sub` — set a course's `next` status for a student by email; creates the student if new (body: {name,email,course,group,status})
- `POST ?action=email_scan` — scans unread+flagged inbox (union), categorizes (ks26/monthly/initiation/q/other), auto-answers+auto-files Rudra-Șiva (location detected) and eligible AMRITA/impulsionare signups (sends confirmation via `send_admin`, writes `ks26.csv`/`mm_initiation.csv`, returned under `cats.auto`), attaches a payment-status lookup to "didn't receive course X" (`q`) emails, and returns a draft for every other message — nothing else is auto-sent (body: {"mark_read":bool})
- `POST ?action=send_admin` — send one reply as `contact@nicolaecatrina.com`, archives a copy to `INBOX.Sent` (body: {to,subject,message})

See the `daily-orders` skill (`.claude/skills/daily-orders/`) for the daily WooCommerce order-intake
workflow, and the `mails` skill (`.claude/skills/mails/`) for the general inbox triage above
(`/mails` command). Draft-first is the standing rule for all email replies — only the two named
auto-answer cases skip the draft step.

## Admin Table (yoga.html) Features
- Dark theme, gold text, system-ui font
- Course badges header: one row per course, each with All + group buttons (G6, G7, etc.)
- Active course/group highlighted; clicking badge filters table
- 4 columns: Name (with search input + count), Email (with search input + Copy button), Next Month, Current Month
- Name column search and Email column search inputs built into the header row
- Copy button: copies semicolons-separated emails of paid (P/F/G) students for current course/group to clipboard (ready for BCC)
- Month columns show current and next month names, sortable
- Subscription cell dropdown: Empty/P/F/G/S with color-coded badges
- Name click: shows note input (Enter to save), green name = has note, hover = tooltip
- Add subscriber form: open by default, fields for Name/Email/Group#
- Session links panel shown per group (below bar)
- Vimeo import bar: import class video links by range (e.g. 50-53)
- Command console (fixed bottom bar): type `/daily-orders [days]` to scan unread orders, review with dup-flags, insert selected (next=P), and mark emails read — in-app version of the `daily-orders` skill. `/help` lists commands.

## Student Portal (student.html) Features
- Login with 5-digit code (individual digit inputs with auto-advance)
- "Don't have a code?" link sends code to student email
- Dashboard shows enrolled courses as collapsible cards
- Each card: course badge, label, current status, month info
- Expanded card shows session links from the Sessions table: group sessions (`id` = courseId-G#, no email) plus private sessions whose `email` matches the student (private overrides public with the same `session` name)
- Session stays in sessionStorage

## Security (airtable-proxy.php)
- CORS restricted to `https://nicolaecatrina.com` only (not `*`)
- Requests with foreign `HTTP_ORIGIN` get 403; empty origin (same-server/curl) allowed
- `sendemail` rate-limited: max 10 requests/hour per IP (file-based, stored in sys_get_temp_dir())

## Important Notes
- Airtable REST API returns field NAMES as keys in `fields`, not field IDs
- Use `fv(f, fieldId, fieldName)` helper in JS to check both formats safely
- PHP 7.4.33 on server, Apache
- NEVER hardcode or expose the Airtable token in client-side code
- AT_TOKEN is hardcoded only in airtable-proxy.php on the server side
- Group filter uses `subscriptions[courseId].G` field (string, e.g. "6" for G6)
- `activeCourse` default must match a real course ID (e.g. "YTT-M1"), not "YM1"

## Monthly Transition (monthly_transition.py)
Automatic monthly subscription transition: `curr ← next`, `next` decremented, same rules as `doTransition` in yoga.html.

- **Where it runs:** on ONE Mac, through LaunchAgent `com.nc.monthly-transition` at 00:05 on the 1st. Automatic runs happen only on days 1–2. The server does not run it. The script calls `airtable-proxy.php` over HTTPS and uploads its status by FTP.
- **Server copy:** `public_html/app/monthly_transition.py`, for setting up other Macs. Keep it equal to the repo file: `bash update.sh monthly_transition.py` after each change. It holds no secrets; credentials come from `.deploy.prod.env`.
- **Status and dashboard:** each run publishes `app/transition_status.json` (month, status, message; no names or record IDs). `yoga.html` shows a red banner for failed or rolled-back runs.
- **Before writing:** saves `backups/students_backup_*_pre-transition.json` and `backups/payments_pre-transition_*.csv`. Reads the server status and stops if this month is already `ok` or `rollback_incomplete` (or `rolled_back`, for automatic runs). If the server can't be read, it stops and changes nothing.
- **On failure:** rolls every changed student back from the JSON backup. Students edited since the transition are left alone and reported as `rollback_incomplete`. A failure before any write is retried on day 2.
- **Manual run** (only to retry or catch up): from the project folder, `python3 monthly_transition.py --force`. Check `backups/transition_state.json` first. Never run it for a month the browser transition already covered.
- **Do not use** the in-browser ⚡ Transition button. It is hidden on yoga.html; its ↩ Rollback button is only for browsers where a button transition ran.

**Setup on another Mac:**
1. Clone the repo (or copy the project folder). Copy `.deploy.prod.env` by hand. Never commit it.
2. Python 3 must exist at the path in the plist. The template uses `/opt/homebrew/bin/python3` (Apple Silicon Homebrew). Intel Macs use `/usr/local/bin/python3`.
3. Load the scheduled run on ONE Mac only. Copy `com.nc.monthly-transition.plist.example` to `~/Library/LaunchAgents/com.nc.monthly-transition.plist`, replace `/PATH/TO/nc` and `YOUR_USER`, then run `launchctl bootstrap gui/$(id -u) ~/Library/LaunchAgents/com.nc.monthly-transition.plist`.
4. Do NOT load the schedule on a second Mac. Each Mac keeps its own state, so two scheduled runs would apply the transition twice. A second Mac can run `--force` by hand, after checking the dashboard status.

## Setup on a New Machine
1. Copy all project files to a local folder
2. Open `NicolaeCatrina.code-workspace` in VS Code
3. Ensure `curl` installed
4. `.deploy.prod.env` must be present with FTP credentials (FTP_HOST, FTP_USER, FTP_PASS)
5. `bash update.sh student.html` (or `airtable-proxy.php`) to deploy — do NOT deploy `yoga.html`
6. `bash watch-deploy.sh` to auto-deploy on file save
7. Note: Chrome auto-refresh in update.sh requires macOS (osascript) — skipped silently on other OS
8. Monthly transition: only on the Mac that runs the schedule. See "Monthly Transition" above.
