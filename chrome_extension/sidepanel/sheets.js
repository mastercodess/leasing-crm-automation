/**
 * Google Sheets data layer for the side panel.
 *
 * Talks DIRECTLY to the Sheets API v4 using the agent's own Workspace identity
 * (chrome.identity). No Apps Script web app, no shared secret. Each write is
 * stamped with the agent's email ("Last Updated By").
 *
 * Requires (see README):
 *   - manifest oauth2.client_id set to a real OAuth client for this extension,
 *   - the agent's Google Workspace account shared on both sheets
 *     (Editor on the store sheet, Viewer on the rent roll).
 */

import { CONFIG, STORE_COLUMNS, normalizeUnit } from './config.js';

const SHEETS_BASE = 'https://sheets.googleapis.com/v4/spreadsheets';

// ---- Auth -----------------------------------------------------------------

function getAuthToken(interactive) {
  return new Promise((resolve, reject) => {
    chrome.identity.getAuthToken({ interactive }, (token) => {
      if (chrome.runtime.lastError || !token) {
        reject(new Error(chrome.runtime.lastError?.message || 'No auth token'));
        return;
      }
      resolve(token);
    });
  });
}

function removeCachedToken(token) {
  return new Promise((resolve) => {
    if (!token) return resolve();
    chrome.identity.removeCachedAuthToken({ token }, () => resolve());
  });
}

export function getUserEmail() {
  return new Promise((resolve) => {
    try {
      chrome.identity.getProfileUserInfo({ accountStatus: 'ANY' }, (info) => {
        resolve((info && info.email) || '');
      });
    } catch (e) {
      resolve('');
    }
  });
}

/**
 * Authenticated fetch against the Sheets API. Retries once on 401 by clearing
 * the cached token. `interactive` only matters on the first acquisition.
 */
async function apiFetch(url, options = {}, interactive = false) {
  let token = await getAuthToken(interactive);
  const doFetch = async (tok) =>
    fetch(url, {
      ...options,
      headers: {
        Authorization: `Bearer ${tok}`,
        ...(options.body ? { 'Content-Type': 'application/json' } : {}),
        ...(options.headers || {}),
      },
    });

  let resp = await doFetch(token);
  if (resp.status === 401) {
    await removeCachedToken(token);
    token = await getAuthToken(interactive);
    resp = await doFetch(token);
  }
  if (!resp.ok) {
    const text = await resp.text().catch(() => '');
    throw new Error(`Sheets API ${resp.status}: ${text.slice(0, 300)}`);
  }
  return resp.status === 204 ? null : resp.json();
}

/** Force an interactive sign-in so the user can grant access on first run. */
export async function signIn() {
  const token = await getAuthToken(true);
  await removeCachedToken(token); // don't keep an interactive token pinned; re-acquire silently later
  return true;
}

function range(tab, a1) {
  return encodeURIComponent(`${tab}!${a1}`);
}

// ---- Store tab bootstrap --------------------------------------------------

export async function ensureStoreTab() {
  const meta = await apiFetch(
    `${SHEETS_BASE}/${CONFIG.STORE_SHEET_ID}?fields=sheets.properties(title)`,
    {},
    true // first call of the session: allow interactive consent
  );
  const titles = (meta.sheets || []).map((s) => s.properties.title);
  if (titles.includes(CONFIG.STORE_TAB)) return;

  await apiFetch(`${SHEETS_BASE}/${CONFIG.STORE_SHEET_ID}:batchUpdate`, {
    method: 'POST',
    body: JSON.stringify({
      requests: [{ addSheet: { properties: { title: CONFIG.STORE_TAB } } }],
    }),
  });
  await apiFetch(
    `${SHEETS_BASE}/${CONFIG.STORE_SHEET_ID}/values/${range(
      CONFIG.STORE_TAB,
      'A1'
    )}:append?valueInputOption=RAW`,
    { method: 'POST', body: JSON.stringify({ values: [STORE_COLUMNS] }) }
  );
}

// ---- Rent roll green check ------------------------------------------------

/**
 * Returns the rent-roll Status text for a unit (e.g. "Moving In"), or null if
 * the unit isn't found. Locates the header row dynamically so we don't depend
 * on exact row/column positions.
 */
export async function readRentRollStatus(unit) {
  const wantUnit = normalizeUnit(unit);
  if (!wantUnit) return null;

  const data = await apiFetch(
    `${SHEETS_BASE}/${CONFIG.RENT_ROLL_SHEET_ID}/values/${range(
      CONFIG.RENT_ROLL_TAB,
      'A1:R400'
    )}`
  );
  const rows = data.values || [];
  if (!rows.length) return null;

  // Find the header row (contains both "Unit #" and "Status").
  let headerIdx = -1;
  let colUnit = -1;
  let colStatus = -1;
  for (let i = 0; i < Math.min(rows.length, 8); i++) {
    const r = rows[i].map((c) => String(c).trim().toLowerCase());
    const u = r.indexOf('unit #');
    const s = r.indexOf('status');
    if (u !== -1 && s !== -1) {
      headerIdx = i;
      colUnit = u;
      colStatus = s;
      break;
    }
  }
  if (headerIdx === -1) return null;

  for (let i = headerIdx + 1; i < rows.length; i++) {
    const row = rows[i];
    if (!row || colUnit >= row.length) continue;
    if (normalizeUnit(row[colUnit]) === wantUnit) {
      return colStatus < row.length ? String(row[colStatus]).trim() : '';
    }
  }
  return null;
}

// ---- Checklist state CRUD -------------------------------------------------

function rowKeyMatches(row, gid, type) {
  return (
    String(row[0] || '').trim().toLowerCase() === gid.toLowerCase() &&
    String(row[1] || '').trim().toLowerCase() === type.toLowerCase()
  );
}

/** Returns the 1-based sheet row number for (gid,type), or 0 if not present. */
async function findRowNumber(gid, type) {
  const data = await apiFetch(
    `${SHEETS_BASE}/${CONFIG.STORE_SHEET_ID}/values/${range(CONFIG.STORE_TAB, 'A2:B')}`
  );
  const rows = data.values || [];
  for (let i = 0; i < rows.length; i++) {
    if (rowKeyMatches(rows[i], gid, type)) return i + 2; // +2: header + 0-based
  }
  return 0;
}

/** Returns { state, progress } for (gid,type), or null if no saved row. */
export async function loadChecklist(gid, type) {
  const data = await apiFetch(
    `${SHEETS_BASE}/${CONFIG.STORE_SHEET_ID}/values/${range(CONFIG.STORE_TAB, 'A2:H')}`
  );
  const rows = data.values || [];
  for (const row of rows) {
    if (rowKeyMatches(row, gid, type)) {
      let state = null;
      try {
        state = row[4] ? JSON.parse(row[4]) : null;
      } catch (e) {
        state = null;
      }
      return { state, progress: row[5] || '', updatedBy: row[7] || '', updatedAt: row[6] || '' };
    }
  }
  return null;
}

/** Upsert (gid,type) with the full row. Last-write-wins on the JSON blob. */
export async function saveChecklist({ gid, type, name, unit, state, progress, by }) {
  const rowValues = [
    gid,
    type,
    name || '',
    normalizeUnit(unit) || '',
    JSON.stringify(state),
    progress || '',
    new Date().toISOString(),
    by || '',
  ];

  const rowNum = await findRowNumber(gid, type);
  if (rowNum) {
    await apiFetch(
      `${SHEETS_BASE}/${CONFIG.STORE_SHEET_ID}/values/${range(
        CONFIG.STORE_TAB,
        `A${rowNum}:H${rowNum}`
      )}?valueInputOption=RAW`,
      { method: 'PUT', body: JSON.stringify({ values: [rowValues] }) }
    );
  } else {
    await apiFetch(
      `${SHEETS_BASE}/${CONFIG.STORE_SHEET_ID}/values/${range(
        CONFIG.STORE_TAB,
        'A1'
      )}:append?valueInputOption=RAW`,
      { method: 'POST', body: JSON.stringify({ values: [rowValues] }) }
    );
  }
  return rowValues[6]; // ISO timestamp written
}

/**
 * Best-effort prefill: the move-in date the scraper already recorded for this
 * guest card in the move-ins tab (column F). Returns '' if not found.
 */
export async function getTrackerMoveInDate(gid) {
  try {
    const data = await apiFetch(
      `${SHEETS_BASE}/${CONFIG.STORE_SHEET_ID}/values/${range('MOVEINS', 'A2:F')}`
    );
    const rows = data.values || [];
    for (const r of rows) {
      if (String(r[0] || '').trim().toLowerCase() === gid.toLowerCase()) return r[5] || '';
    }
  } catch (e) {
    /* tracker tab may not exist yet — ignore */
  }
  return '';
}
