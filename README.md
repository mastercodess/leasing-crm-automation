# Leasing CRM Automation

Python automation that logs into a Yardi **Voyager 8 / CRM IQ** leasing CRM with a
headless browser, scrapes and exports operational reports, and writes them into
Google Sheets on a schedule. It replaces four recurring manual reporting tasks for
a ~220-unit multifamily community, plus a Chrome side-panel extension and a Google
Apps Script backend that turn the same data into per-applicant checklists and a
Google Chat assistant.

The CRM (Yardi CRM IQ on the Elevate platform) has no usable API for these reports,
so everything is driven through the browser UI.

---

## What this does

A [Playwright](https://playwright.dev/python/) (Chromium) browser is launched in a
**persistent context** so the CRM's SMS 2FA only has to be completed once; the saved
profile keeps the session alive for the CRM's 7-day "remember this device" window.
Four independent jobs log in through that shared session, navigate Yardi's Angular
single-page app, and each produce one output:

| Job | Reads from CRM IQ | Writes to Google Sheets | Library path |
|---|---|---|---|
| **Rent roll** | Unit Vacancy report, exported to Excel | A formatted, color-coded rent roll tab | Playwright → `pandas`/`openpyxl` + `pdfplumber` → `gspread` |
| **DAR** (Daily Activity Report) | Box Score Summary + Lead Stage Summary | A weekly DAR tab with per-day columns | Playwright → `gspread` |
| **Performance** | Lead Stage Summary, per-agent | A weekly team-performance tab | Playwright → `gspread` |
| **Applicant / move-in tracker** | Agent dashboard "Applicants" pipeline buckets | Two upserted pipelines (applications, move-ins) | Playwright → `gspread` |

Google Sheets access uses a **service account** (`google-auth` credentials) via
`gspread`. Runs are triggered by **Windows Task Scheduler** invoking the `run_*.bat`
scripts; no run is interactive except the first-time 2FA login.

---

## Why it exists

Before this, a leasing agent did all four tasks by hand in the CRM UI:

- **Rent roll** — several times a day, cross-referencing the CRM's live occupancy
  against a master pricing spreadsheet and hand-coloring units by availability.
- **DAR** — every evening, copying Box Score and lead-source numbers out of the CRM
  into a daily activity report.
- **Weekly performance** — every Monday, tallying each agent's leads, tours,
  applications, and approvals from the CRM's Lead Stage report.
- **Applicant/move-in tracking** — continuously chasing which applicants were stuck
  at which stage (application in progress, non-approved, lease not sent, etc.).

Each was repetitive, error-prone, and pulled agents off leasing. These jobs run the
same clicks on a schedule and land the results in the sheets the team already uses.

---

## How it works

**1. Login (`rent_roll/crm_export.py: login`).** Playwright opens the CRM URL in the
persistent Chromium profile. The code detects which of several states the page is in
— already authenticated, the Yardi "Database Selection" page, a CRM IQ module
`voyagerselection` redirect, the 2FA code page, or a fresh login form — and handles
each. On a fresh device it pauses (visible mode) for the human to type the SMS code
and checks "remember this device"; after that, headless runs reuse the cookie.

**2. Role + database selection (`_handle_database_selection`).** Yardi defaults a
re-authenticated session to whatever role it wants, which is often a Maintenance IQ
role with no access to the leasing reports. The code explicitly walks *Change Role →
CRM IQ leasing role → database*, zooming the browser out so the full role list fits
the viewport, and clicks the target rows with CDP-trusted mouse events (Angular
ignores synthetic `HTMLElement.click()` events on these components).

**3. Navigate + filter the report.** Each job goes straight to its report URL
(`/crmiqnet/content2/reports/unitvacancy`, `.../boxscoresummary`,
`.../leadstagesummary`) and fills the Angular filter bar — property autocomplete,
summary type, date range — again using trusted mouse events and reading back field
state to confirm Angular actually registered the selection before clicking Display.

**4. Extract.**
- *Rent roll* opens the report's split "Display" button dropdown and triggers the
  **Excel export**, capturing the download.
- *DAR / performance* scrape the rendered report tables via `page.evaluate`, and for
  the DAR's daily breakdown, click into each Box Score cell's drill-down and count
  rows by day.
- *Applicant tracker* clicks each pipeline bucket on the agent dashboard and reads
  the resulting table (the dashboard URL never changes, so navigation is 100% DOM).

**5. Transform.**
- The **rent roll** is the most involved: `rent_roll/sheets_writer.py` parses the CRM
  Excel export (`pandas`) for live occupancy, merges a **master Excel** (floor plans,
  square footage, cell-color legend via `openpyxl`) and a **master PDF** (market rent
  and net-effective pricing via `pdfplumber`), enriches it with pending applications
  from the tracker sheet, then derives each unit's status and row color from a single
  `GREEN_STATUSES` source of truth.
- The **DAR** and **performance** builders assemble scraped numbers into the exact
  weekly-tab layout the team expects.

**6. Load.** `gspread` writes the result: the rent-roll job replaces the rent-roll
tab (values + colors); DAR and performance create/update a per-week tab named by date
(e.g. `DAR 7-6 - 7-12`); the tracker upserts rows keyed by CRM guest-card ID so
extension-owned columns are never overwritten.

Every step also saves a timestamped screenshot to `screenshots/` and prints progress
to a per-job log in `logs/`, so a failed scheduled run can be diagnosed after the
fact.

### Beyond the Python jobs

- **`chrome_extension/`** — a Manifest V3 side-panel extension. On a qualifying CRM
  IQ guest card (status flag ∈ applicant / approved / future-resident **and** the
  unit is green on the rent roll) it shows the applicant or move-in checklist and
  stores per-item progress in a `CHECKLIST_STATE` tab of the tracker workbook via the
  Sheets API. Detection is DOM-based because the CRM URL never changes. See
  `chrome_extension/README.md`.
- **`apps_script/`** — the Google Apps Script backing the tracker workbook: sheet
  initialization, a `doGet` web app (`ApplicantList.html`), and a Google Chat
  slash-command bot (`/app`, `/movein`, `/update`, `/assist`, daily briefing).

---

## Repository layout

```
rent_roll/        Unit Vacancy export → merged, colored rent roll  (flagship)
dar/              Box Score + Lead Stage → weekly Daily Activity Report
performance/      Lead Stage per-agent → weekly team performance report
applicants/       Agent-dashboard pipeline scraper (applications + move-ins)
                  discovery.py documents how the Angular DOM was reverse-engineered
chrome_extension/ MV3 side-panel checklist extension (pairs with the tracker sheet)
apps_script/      Apps Script backend + Google Chat bot for the tracker workbook
run_*.bat         Windows Task Scheduler entry points (one per job)
requirements.txt  Python dependencies
.env.example      Every configuration value, documented
```

Each Python package follows the same shape: `config.py` (settings), a scraper/export
module, a builder/writer module, and `main.py` (CLI orchestrator with `--visible` and
`--dry-run` flags).

---

## Setup

Assumes Python 3.12+ is installed. Nothing else is assumed.

```bash
# 1. Clone
git clone https://github.com/<you>/leasing-crm-automation.git
cd leasing-crm-automation

# 2. Install dependencies + the Playwright browser
python -m venv .venv
.venv\Scripts\activate            # Windows;  source .venv/bin/activate on macOS/Linux
pip install -r requirements.txt
playwright install chromium

# 3. Configure
copy .env.example .env            # cp on macOS/Linux
#   edit .env with your CRM login, Sheet IDs, property name, etc.

# 4. Add the Google service-account key
#   Create a service account, download its JSON key to:
#     credentials/service_account.json
#   Share each target Google Sheet with the service account's client_email (Editor).

# 5. First run — VISIBLE, so you can complete SMS 2FA once
python -m rent_roll.main --visible --dry-run
#   Enter the 2FA code in the browser and check "remember this device".
#   The session is saved to .browser_state/ for subsequent headless runs.

# 6. Normal run
python -m rent_roll.main          # or dar.main / performance.main / applicants.main
```

Schedule the jobs by pointing Windows Task Scheduler at the `run_*.bat` files (each
`cd`s to its own directory and appends to `logs/`).

---

## Configuration

Every value lives in `.env` (git-ignored). `.env.example` is the template.

| Variable | What it is | Where to find it |
|---|---|---|
| `CRM_URL` | CRM IQ agent-dashboard URL; the host is your Yardi Elevate tenant subdomain | Your CRM address bar |
| `CRM_USERNAME` / `CRM_PASSWORD` | CRM login with the CRM IQ leasing role | Your Yardi credentials |
| `GOOGLE_SHEET_ID` | Rent roll workbook | `docs.google.com/spreadsheets/d/<ID>/edit` |
| `PERFORMANCE_SHEET_ID` | Weekly performance workbook | Sheet URL |
| `TRACKER_SHEET_ID` | Applicant/move-in tracker workbook (shared with the extension) | Sheet URL |
| `GOOGLE_CREDENTIALS_PATH` | Path to the service-account JSON key | You create it (default `credentials/service_account.json`) |
| `RENT_ROLL_WORKSHEET` | Tab the rent-roll job writes to | Your rent roll workbook |
| `TRACKER_APPLICATIONS_WORKSHEET` / `TRACKER_MOVEINS_WORKSHEET` | Tracker tab names | Your tracker workbook |
| `MASTER_RENT_ROLL_XLSX` | Master Excel: floor plans, SF, cell-color legend | You maintain it |
| `MASTER_RENT_ROLL_PDF` | Master PDF: market rent + net-effective pricing | You maintain it |
| `DOWNLOAD_DIR` | Scratch dir for CRM exports | Any writable path (default `downloads`) |
| `PROPERTY_NAME` | Full property name typed into the report property filter | Your CRM |
| `PROPERTY_SEARCH_TOKEN` | Short autocomplete token (defaults to first word of `PROPERTY_NAME`) | — |
| `CRM_DB_NAME` | Database row clicked on Yardi's voyagerselection page | Your Yardi setup |
| `CRM_ROLE_NAME` | CRM IQ leasing role to select (not Maintenance IQ) | Your Yardi roles |
| `TEAM_AGENTS` | Comma-separated agent names, matched against the CRM's Lead Stage table | Your team |

---

## Known limitations

This is glue between a browser and a CRM that were never meant to be automated.
It works reliably in its environment, with real constraints:

- **Brittle to CRM UI changes.** Detection and navigation depend on Yardi's current
  Angular DOM, `data-selenium-id` attributes, ng-select widgets, and report URLs. A
  Yardi front-end update can break a job until selectors are re-derived. Failures are
  designed to be loud (screenshots + logs) rather than silent.
- **Must run on a machine with CRM access, using a persisted session.** Auth lives in
  the `.browser_state/` Chromium profile. The first run must be **visible** to
  complete SMS 2FA; after that the "remember this device" cookie lasts ~7 days, then a
  visible re-auth is required. Headless runs cannot solve a fresh 2FA challenge.
- **Yardi role/database selection is fragile.** The correct leasing role must be
  selected or the report URLs bounce; the script forces it, but this is the most
  failure-prone step and assumes the account actually has that role.
- **Resolution / zoom dependent.** Jobs run at fixed viewports (1920×1080 for rent
  roll and the tracker, 2560×1440 for DAR and performance) and rely on zooming the
  browser out to fit Yardi's role list on screen. Different resolutions or zoom
  levels can move elements out of the clickable area.
- **Windows-oriented.** The schedulers are `.bat` files run under Windows Task
  Scheduler on a Windows Server host. The Python is cross-platform, but the
  scheduling and the "always-on machine with the CRM session" assumption are not.
- **Jobs sharing a browser profile cannot start in the same minute.** Two Playwright
  processes pointing at the same `.browser_state/` collide, so the schedule staggers
  them (the DAR uses a separate `.browser_state_dar/` profile for this reason).
- **Some source data is user-maintained.** Market-rent and net-effective pricing come
  from a master PDF/Excel that a human keeps current; the automation does not derive
  pricing.
- **Known CRM data quirk.** The CRM's Box Score can serve a stale cache; the DAR
  cross-checks it against the independently-scraped tracker, but this is a mitigation,
  not a guarantee.
- **Single property, no automated tests.** Built for one community; correctness is
  verified by `--dry-run` output and screenshots rather than a test suite.
- **The Chrome extension is not fully deployed.** It runs unpacked but needs its own
  OAuth client ID and the two sheets shared with each agent before it works (see its
  README).

---

## Status

Actively in use for a single ~220-unit multifamily community on Yardi Voyager 8 /
CRM IQ, run from a Windows Server host that holds the CRM session.

- **Rent roll, DAR, and performance** — complete and scheduled (rent roll several
  times a day during office hours, DAR each evening, performance weekly on Monday).
- **Applicant / move-in tracker** — in use and scheduled; still being refined.
- **Chrome extension + Apps Script** — built; the extension is pending its OAuth
  client ID and sheet sharing before full rollout.

Consumed by a small leasing team (three agents and a manager) through the Google
Sheets and Google Chat they already use.

---

*Published as a portfolio piece. All credentials, real Sheet IDs, tenant/applicant
data, and business identifiers have been removed or replaced with placeholders; the
running deployment reads real values from a local, git-ignored `.env`.*
