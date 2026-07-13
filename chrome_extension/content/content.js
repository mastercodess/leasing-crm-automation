/**
 * Leasing Checklist - content script (CRM IQ pages).
 *
 * CRM IQ is an Angular SPA: the URL does NOT change between the dashboard, a
 * guest card, etc., so we cannot rely on it for anything. Instead we read the
 * guest-card header out of the DOM and re-read it whenever Angular re-renders
 * #maincontent.
 *
 * Header anchors (confirmed from a live guest card):
 *   - Page host:   <app-prospect-page>
 *   - Name:        [data-selenium-id="ds-prospectGuestName"]   e.g. "Jane Doe"
 *   - Meta line:   .metadata-line > span.meta-block  (property / unit / p-code / status flag)
 *       * p-code:  /\b[pr]\d{7}\b/                    e.g. "p0000000"
 *       * unit:    /^Unit\s+(.+)$/i                   e.g. "Unit 101"
 *       * status:  one of the status vocabulary       e.g. "Applicant" / "Approved" / "Future Resident"
 *       * else:    property name                      e.g. "Maple Court Apartments"
 *
 * We only EXTRACT here. The panel decides activation/gating, so the rule lives
 * in one place (sidepanel/config.js).
 */
(() => {
  'use strict';

  // Known guest-card status flags (lowercased, whitespace-collapsed). Used only
  // to TAG which meta-block is the status; the panel decides which ones activate.
  const STATUS_WORDS = new Set([
    'prospect',
    'applicant',
    'approved',
    'future resident',
    'resident',
    'eviction resident',
    'cancelled',
    'canceled',
    'denied',
    'past resident',
  ]);

  const GID_RE = /\b([pr]\d{7})\b/i;
  const UNIT_RE = /^unit\s+(.+)$/i;

  let lastSerialized = '';
  let debounceTimer = null;

  function norm(s) {
    return (s || '').replace(/ /g, ' ').replace(/\s+/g, ' ').trim();
  }

  function readHeader() {
    const nameEl = document.querySelector('[data-selenium-id="ds-prospectGuestName"]');
    const onProspectPage = !!document.querySelector('app-prospect-page');
    if (!nameEl || !onProspectPage) {
      return { isGuestCard: false };
    }

    const name = norm(nameEl.textContent);

    // Collect the meta-block spans (dedupe by element across the two selectors).
    const blockEls = new Set([
      ...document.querySelectorAll('.metadata-line .meta-block'),
      ...document.querySelectorAll('.page-header-section .meta-block'),
    ]);

    let gid = '';
    let unit = '';
    let status = '';
    let property = '';
    const metaBlocks = [];

    for (const el of blockEls) {
      const text = norm(el.textContent);
      if (!text) continue;
      metaBlocks.push(text);

      const gidMatch = text.match(GID_RE);
      if (gidMatch && !gid) {
        gid = gidMatch[1].toLowerCase();
        continue;
      }
      const unitMatch = text.match(UNIT_RE);
      if (unitMatch && !unit) {
        unit = norm(unitMatch[1]);
        continue;
      }
      if (STATUS_WORDS.has(text.toLowerCase()) && !status) {
        status = text;
        continue;
      }
      // Anything left over that isn't the name is treated as the property name.
      if (!property && text.toLowerCase() !== name.toLowerCase()) {
        property = text;
      }
    }

    return {
      isGuestCard: true,
      name,
      gid,
      unit,
      property,
      status,
      statusNormalized: status.toLowerCase(),
      metaBlocks,
    };
  }

  function broadcastIfChanged() {
    const header = readHeader();
    const serialized = JSON.stringify(header);
    if (serialized === lastSerialized) return;
    lastSerialized = serialized;
    try {
      chrome.runtime.sendMessage({ type: 'SYNC_HEADER_UPDATE', payload: header });
    } catch (e) {
      // Extension context invalidated (reloaded). Ignore.
    }
  }

  function scheduleBroadcast() {
    clearTimeout(debounceTimer);
    debounceTimer = setTimeout(broadcastIfChanged, 300);
  }

  // Respond to the panel's on-demand request for the current header.
  chrome.runtime.onMessage.addListener((msg, _sender, sendResponse) => {
    if (msg && msg.type === 'SYNC_GET_HEADER') {
      sendResponse(readHeader());
    }
    return false; // synchronous response
  });

  // Watch the Angular outlet for re-renders (route changes, status flips, etc.).
  const root = document.getElementById('maincontent') || document.body;
  const observer = new MutationObserver(scheduleBroadcast);
  observer.observe(root, { childList: true, subtree: true, characterData: true });

  // Initial reads: Angular may still be painting, so probe a few times early.
  scheduleBroadcast();
  [500, 1200, 2500].forEach((ms) => setTimeout(broadcastIfChanged, ms));
})();
