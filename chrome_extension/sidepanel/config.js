/**
 * Central configuration + gating rules. Single source of truth for:
 *   - which Google Sheets we read/write,
 *   - what counts as a "green" unit,
 *   - which guest-card status flags activate the panel and which checklist they map to.
 */

export const CONFIG = {
  // Shared store: the applicant tracker workbook (same ID as TRACKER_SHEET_ID in the
  // Python .env). We add a CHECKLIST_STATE tab here; the applications / move-ins tabs
  // already live here. Paste your own Sheet ID.
  STORE_SHEET_ID: 'YOUR_TRACKER_SHEET_ID',
  STORE_TAB: 'CHECKLIST_STATE',

  // Rent roll workbook (same ID as GOOGLE_SHEET_ID in .env) — read-only, green check.
  RENT_ROLL_SHEET_ID: 'YOUR_RENT_ROLL_SHEET_ID',
  RENT_ROLL_TAB: 'Rent Roll',

  // For v1 we only operate at a single property. Left null = do not gate on property.
  EXPECTED_PROPERTY: null,
};

// CHECKLIST_STATE column order (A..H). The extension creates the tab + header if missing.
export const STORE_COLUMNS = [
  'Guest Card ID', // A — key part 1
  'Checklist Type', // B — key part 2 ("applicant" | "movein")
  'Name', // C — human-readable
  'Unit', // D — human-readable
  'State JSON', // E — the full serialized checklist state
  'Progress', // F — e.g. "12/30"
  'Last Updated', // G — ISO timestamp
  'Last Updated By', // H — agent email
];

// Statuses that paint a unit green on the rent roll (mirrors rent_roll GREEN_STATUSES).
// Compared case-insensitively.
export const GREEN_STATUSES = new Set([
  'vacant rented',
  'vacant rented ready',
  'applied',
  'moving in',
  'review applicant status',
]);

// Guest-card status flag -> which checklist is the DEFAULT. Only these activate
// the panel; every other flag (prospect / resident / denied / cancelled / ...)
// leaves the panel blank.
export const STATUS_TO_CHECKLIST = {
  applicant: 'applicant',
  approved: 'movein',
  'future resident': 'movein',
};

export function checklistTypeForStatus(statusNormalized) {
  return STATUS_TO_CHECKLIST[(statusNormalized || '').trim()] || null;
}

export function isGreenStatus(statusText) {
  return GREEN_STATUSES.has((statusText || '').trim().toLowerCase());
}

// Normalize a unit label ("Unit 202", "202", "202.0") down to its digits for matching.
export function normalizeUnit(u) {
  const m = String(u == null ? '' : u).match(/(\d{2,4})/);
  return m ? m[1] : String(u || '').trim();
}
