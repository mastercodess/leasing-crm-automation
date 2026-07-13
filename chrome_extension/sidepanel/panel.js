/**
 * Side-panel orchestrator.
 *
 * Flow: read the active tab's guest-card header (from the content script) ->
 * decide activation (status flag + rent-roll green check) -> load the shared
 * checklist state -> render -> autosave on edits.
 *
 * The panel is opened only by the toolbar icon (background.js). It reflects
 * whatever guest card is in the active tab and goes blank everywhere else.
 */

import { checklistTypeForStatus, isGreenStatus, normalizeUnit } from './config.js';
import {
  ensureStoreTab,
  readRentRollStatus,
  loadChecklist,
  saveChecklist,
  getUserEmail,
  getTrackerMoveInDate,
} from './sheets.js';
import { emptyApplicantState, emptyMoveinState, newPerApplicant } from './checklist_defs.js';
import { renderApplicant, computeApplicantProgress } from './applicant.js';
import { renderMovein, computeMoveinProgress } from './movein.js';

// ------------------------------- DOM refs -------------------------------
const el = {
  ctxName: document.getElementById('ctx-name'),
  ctxMeta: document.getElementById('ctx-meta'),
  tabs: document.getElementById('tabs'),
  tabApplicant: document.getElementById('tab-applicant'),
  tabMovein: document.getElementById('tab-movein'),
  progressChip: document.getElementById('progress-chip'),
  savepill: document.getElementById('savepill'),
  blank: document.getElementById('blank'),
  body: document.getElementById('body'),
};

// ------------------------------- State -------------------------------
let activeTabId = null;
let header = null;
let ctxKey = ''; // signature of the current context (gid|status|unit)
let storeReady = false;
let view = null; // { gid, name, unit, defaultType, viewType, state, dirty }
let saveTimer = null;
let evalToken = 0; // guards against out-of-order async evaluations

// ------------------------------- Helpers -------------------------------
function setSavePill(text, cls = '') {
  el.savepill.textContent = text;
  el.savepill.className = 'savepill' + (cls ? ' ' + cls : '');
}

function showBlank(msg) {
  cancelSave();
  view = null;
  el.body.hidden = true;
  el.tabs.hidden = true;
  el.progressChip.hidden = true;
  el.blank.hidden = false;
  el.blank.textContent = msg;
  el.ctxName.textContent = 'Leasing Checklist';
  el.ctxMeta.textContent = '';
  setSavePill('Ready');
}

function showLoading() {
  el.body.hidden = true;
  el.blank.hidden = false;
  el.blank.textContent = 'Loading…';
}

function cancelSave() {
  clearTimeout(saveTimer);
  saveTimer = null;
}

function computeProgress(type, state) {
  return type === 'applicant' ? computeApplicantProgress(state) : computeMoveinProgress(state);
}

function refreshProgressChip() {
  if (!view) return;
  const p = computeProgress(view.viewType, view.state);
  el.progressChip.hidden = false;
  el.progressChip.textContent = `${p.checked}/${p.total}`;
}

// ------------------------------- Header in -------------------------------
async function resolveActiveTab() {
  try {
    const [t] = await chrome.tabs.query({ active: true, currentWindow: true });
    activeTabId = t ? t.id : null;
  } catch (e) {
    activeTabId = null;
  }
}

async function requestHeader() {
  if (activeTabId == null) {
    onHeader({ isGuestCard: false });
    return;
  }
  try {
    const h = await chrome.tabs.sendMessage(activeTabId, { type: 'SYNC_GET_HEADER' });
    onHeader(h || { isGuestCard: false });
  } catch (e) {
    // No content script on this tab (not a CRM IQ page).
    onHeader({ isGuestCard: false });
  }
}

function onHeader(h) {
  header = h;
  const sig = h && h.isGuestCard ? `${h.gid}|${h.statusNormalized}|${h.unit}` : 'none';
  if (sig === ctxKey) return; // nothing meaningful changed
  ctxKey = sig;
  evaluate();
}

// ------------------------------- Gating -------------------------------
async function evaluate() {
  const myToken = ++evalToken;
  cancelSave();

  if (!header || !header.isGuestCard) {
    showBlank('Open a CRM IQ guest card to begin.');
    return;
  }
  const type = checklistTypeForStatus(header.statusNormalized);
  if (!type) {
    showBlank(
      `This guest card is "${header.status || '—'}". The checklist only opens for applicant, approved, or future resident.`
    );
    return;
  }
  if (!header.gid) {
    showBlank('Could not read the guest card ID from the page header.');
    return;
  }

  showLoading();

  // Rent-roll green check (also triggers first-run sign-in via ensureStoreReady below).
  let rrStatus;
  try {
    await ensureStoreReady();
    rrStatus = await readRentRollStatus(header.unit);
  } catch (e) {
    if (myToken !== evalToken) return;
    showBlank('Could not reach Google Sheets — sign-in or sheet access may be needed.\n\n' + e.message);
    return;
  }
  if (myToken !== evalToken) return; // a newer evaluation superseded this one

  if (rrStatus == null) {
    showBlank(`Unit ${header.unit || '?'} was not found on the rent roll, so the checklist stays hidden.`);
    return;
  }
  if (!isGreenStatus(rrStatus)) {
    showBlank(`Unit ${header.unit} is "${rrStatus}" (not green) on the rent roll — checklist hidden.`);
    return;
  }

  view = {
    gid: header.gid,
    name: header.name,
    unit: header.unit,
    defaultType: type,
    viewType: type,
    state: null,
    dirty: false,
  };
  setupTabs();
  await loadAndRender(type, myToken);
}

async function ensureStoreReady() {
  if (storeReady) return;
  await ensureStoreTab();
  storeReady = true;
}

// ------------------------------- Load + render -------------------------------
async function loadAndRender(type, token) {
  view.viewType = type;
  showLoading();

  let loaded = null;
  try {
    loaded = await loadChecklist(view.gid, type);
  } catch (e) {
    if (token && token !== evalToken) return;
    showBlank('Could not load the checklist: ' + e.message);
    return;
  }
  if (token && token !== evalToken) return;

  let state = loaded && loaded.state;
  if (!state) state = await seedEmpty(type);

  view.state = state;
  view.dirty = false;
  renderCurrent();
  updateTabStyles();
  setSavePill(loaded && loaded.updatedBy ? `Synced · last by ${loaded.updatedBy}` : 'Ready');
}

async function seedEmpty(type) {
  if (type === 'applicant') {
    const s = emptyApplicantState();
    if (header.name) {
      const id = crypto.randomUUID();
      s.roster.push({ id, name: header.name });
      s.perApplicant[id] = newPerApplicant();
    }
    return s;
  }
  const s = emptyMoveinState();
  s.details.residentName = header.name || '';
  s.details.unitNumber = normalizeUnit(header.unit) || header.unit || '';
  try {
    const d = await getTrackerMoveInDate(view.gid);
    if (d) s.details.moveInDate = d;
  } catch (e) {
    /* ignore */
  }
  return s;
}

function renderCurrent() {
  el.blank.hidden = true;
  el.body.hidden = false;
  el.tabs.hidden = false;

  const ctx = {
    onChange: scheduleSave,
    requestRerender: renderCurrent, // structural changes only; no sheet reload
  };

  if (view.viewType === 'applicant') renderApplicant(el.body, view.state, ctx);
  else renderMovein(el.body, view.state, ctx);

  // Header context line
  el.ctxName.textContent = view.name || 'Guest card';
  el.ctxMeta.innerHTML = '';
  if (view.unit) el.ctxMeta.append(document.createTextNode(view.unit + ' · '));
  const badge = document.createElement('span');
  badge.className = 'status-badge';
  badge.textContent = header.status || view.defaultType;
  el.ctxMeta.append(badge);

  refreshProgressChip();
}

// ------------------------------- Tabs / peek -------------------------------
function setupTabs() {
  el.tabs.hidden = false;
  updateTabStyles();
  el.tabApplicant.onclick = () => switchView('applicant');
  el.tabMovein.onclick = () => switchView('movein');
}

function updateTabStyles() {
  const mark = (btn, type) => {
    btn.classList.toggle('active', view && view.viewType === type);
    const isDefault = view && view.defaultType === type;
    btn.textContent = (type === 'applicant' ? 'Applicant' : 'Move-in') + (isDefault ? ' •' : '');
  };
  mark(el.tabApplicant, 'applicant');
  mark(el.tabMovein, 'movein');
}

async function switchView(type) {
  if (!view || view.viewType === type) return;
  if (view.dirty) await doSave();
  await loadAndRender(type);
}

// ------------------------------- Autosave -------------------------------
function scheduleSave() {
  if (!view) return;
  view.dirty = true;
  refreshProgressChip();
  setSavePill('Saving…', 'saving');
  clearTimeout(saveTimer);
  saveTimer = setTimeout(doSave, 900);
}

let isSaving = false;
let pendingSave = false;

async function doSave() {
  if (!view) return;
  // Serialize saves: a new row must not be appended twice if edits overlap a save.
  if (isSaving) {
    pendingSave = true;
    return;
  }
  isSaving = true;
  clearTimeout(saveTimer);

  const snapshotType = view.viewType;
  const p = computeProgress(snapshotType, view.state);
  const progStr = `${p.checked}/${p.total}`;
  try {
    const by = await getUserEmail();
    await saveChecklist({
      gid: view.gid,
      type: snapshotType,
      name: view.name,
      unit: view.unit,
      state: view.state,
      progress: progStr,
      by,
    });
    if (view && view.viewType === snapshotType) {
      view.dirty = false;
      setSavePill('✓ Saved', 'saved');
      setTimeout(() => {
        if (view && !view.dirty) setSavePill('Ready');
      }, 2000);
    }
  } catch (e) {
    setSavePill('Save failed', 'error');
    console.error('[SYNC] save failed:', e);
  } finally {
    isSaving = false;
    if (pendingSave) {
      pendingSave = false;
      doSave();
    }
  }
}

// ------------------------------- Wiring -------------------------------
chrome.runtime.onMessage.addListener((msg, sender) => {
  if (msg && msg.type === 'SYNC_HEADER_UPDATE') {
    if (sender.tab && sender.tab.id === activeTabId) onHeader(msg.payload);
  }
});

chrome.tabs.onActivated.addListener(async ({ tabId }) => {
  activeTabId = tabId;
  await requestHeader();
});

chrome.tabs.onUpdated.addListener(async (tabId, info) => {
  if (tabId === activeTabId && (info.status === 'complete' || info.url)) {
    await requestHeader();
  }
});

// Pull other agents' edits when the panel/window regains focus (only if we have
// no unsaved local changes, so we never clobber the agent mid-edit).
window.addEventListener('focus', () => {
  if (view && !view.dirty) loadAndRender(view.viewType);
});

(async function init() {
  await resolveActiveTab();
  await requestHeader();
})();
