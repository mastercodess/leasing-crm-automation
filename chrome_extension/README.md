# Leasing Checklist — Chrome Extension

A native-side-panel Chrome extension that shows the **applicant** or **move-in**
checklist while a leasing agent is on a **qualifying CRM IQ guest card**, and
stores per-item progress in the shared tracker sheet so every agent sees the same
state.

It **never opens on its own** — the agent clicks the toolbar icon. On the
dashboard, a non-qualifying guest card, or any non-CRM page, the panel is blank.

---

## How activation works

The panel shows a checklist only when **both** are true:

1. The guest-card header status flag is **`applicant`**, **`approved`**, or **`future resident`**.
2. That guest card's **unit is green** on the rent roll (`Status` ∈ Vacant Rented / Vacant Rented Ready / Applied / Moving In / Review Applicant Status).

Checklist shown: `applicant` → **applicant checklist** (default), `approved` /
`future resident` → **move-in checklist** (default). A tab lets the agent peek at
the other (the default is marked with a `•`).

Detection is 100% DOM-based (the CRM IQ URL never changes): the content script
reads `[data-selenium-id="ds-prospectGuestName"]` and the `.metadata-line`
meta-blocks, and re-reads on every Angular re-render via a `MutationObserver`.

---

## Files

```
chrome_extension/
  manifest.json            MV3 manifest (side panel, oauth2, host perms)
  background.js            opens the side panel ONLY on toolbar-icon click
  content/content.js       reads the guest-card header, watches SPA re-renders
  sidepanel/
    panel.html / panel.css / panel.js   side-panel shell + orchestrator
    config.js              sheet IDs, green statuses, status→checklist gating
    sheets.js              Google Sheets API access via chrome.identity
    checklist_defs.js      the two checklists (move-in is verbatim from the .txt)
    ui.js                  tiny DOM helpers
    applicant.js           applicant checklist (per-applicant roster + income/pets/rental)
    movein.js              move-in checklist (10 sections, per-section progress)
  README.md
```

Data store: a **`CHECKLIST_STATE`** tab (auto-created) in the applicant tracker
workbook (the `TRACKER_SHEET_ID` sheet). One row per `(guest card id, checklist type)`:
`Guest Card ID | Checklist Type | Name | Unit | State JSON | Progress | Last Updated | Last Updated By`.

---

## One-time setup (≈15 min)

### 1. OAuth client ID (so the extension can use each agent's Workspace login)

1. In your **Google Workspace Google Cloud** console, pick/create a project.
2. **APIs & Services → Enable APIs** → enable **Google Sheets API**.
3. **OAuth consent screen** → User type **Internal** → fill the basics → save.
4. Pin a **stable extension ID** so the same OAuth client works on every agent's
   machine. From the `chrome_extension/` folder generate a key:
   ```bash
   openssl genrsa 2048 | openssl pkcs8 -topk8 -nocrypt -out key.pem
   openssl rsa -in key.pem -pubout -outform DER | openssl base64 -A
   ```
   Add the printed base64 string to `manifest.json` as a top-level `"key": "…"`,
   then load the extension once (step 3 below) — Chrome will show a fixed
   Extension ID. (Keep `key.pem` private; don't commit it.)
5. **Credentials → Create credentials → OAuth client ID → Chrome Extension**,
   paste that Extension ID.
6. Copy the generated client ID into `manifest.json`:
   ```json
   "oauth2": { "client_id": "PASTE_HERE.apps.googleusercontent.com", "scopes": [ … ] }
   ```

### 2. Share the two sheets with the agents

- **Store** (your `TRACKER_SHEET_ID` sheet) → **Editor** for each leasing agent —
  easiest via a Google Group.
- **Rent roll** (your `GOOGLE_SHEET_ID` sheet) → **Viewer**.

### 3. Load the extension

1. `chrome://extensions` → enable **Developer mode** → **Load unpacked** →
   select the `chrome_extension/` folder.
2. Pin the toolbar icon.
3. Open a CRM IQ guest card, click the icon. First run prompts a Google
   sign-in/consent — approve with the agent's Google Workspace account.

---

## Test matrix (Phase 5)

| On screen | Expected |
|---|---|
| `applicant` flag, green unit | Applicant checklist (default), Move-in peek available |
| `approved` / `future resident`, green unit | Move-in checklist (default) |
| `prospect` / `resident` / `denied` / `cancelled` | Blank, with reason |
| Qualifying flag but unit not green | Blank, "not green" reason |
| Dashboard / any non-guest-card page | Blank |
| Non-CRM tab | Blank |
| Toggle a checkbox | "Saving…" → "✓ Saved"; value persists on reopen |
| Add / remove an applicant | Only that applicant's items + income blocks change |
| Same card on a second machine | Sees the same state (refresh-on-focus) |

---

## Notes & troubleshooting

- **Blank with a sign-in/access message** → the agent's account isn't shared on a
  sheet, or the OAuth client ID / consent screen isn't finished.
- **Status badge wording** → gating matches the literal flags `applicant`,
  `approved`, `future resident` (case-insensitive). If CRM IQ ever renames one,
  update `STATUS_TO_CHECKLIST` in `config.js`.
- **No icons** are bundled (Chrome shows a default). Drop PNGs + an `"icons"`
  block in the manifest later if desired.
- **Per-agent identity** ("Last Updated By") comes from the signed-in Chrome
  profile email.
- This talks to the **Sheets API directly** (not the Apps Script web app) to
  avoid extension↔Apps-Script CORS issues. The Apps Script and scraper continue
  to operate on the same workbook independently.
