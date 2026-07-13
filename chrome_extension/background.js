/**
 * Leasing Checklist - background service worker.
 *
 * Sole job: make the toolbar icon the ONLY way the side panel opens.
 * The panel never opens on its own (no auto-open on navigation, no tab events).
 */

// Clicking the toolbar action opens the side panel for the current window.
chrome.runtime.onInstalled.addListener(() => {
  chrome.sidePanel
    .setPanelBehavior({ openPanelOnActionClick: true })
    .catch((err) => console.error('[SYNC] setPanelBehavior failed:', err));
});

// Also set it on startup in case the service worker was respawned.
chrome.runtime.onStartup.addListener(() => {
  chrome.sidePanel
    .setPanelBehavior({ openPanelOnActionClick: true })
    .catch(() => {});
});
