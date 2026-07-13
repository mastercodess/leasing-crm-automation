"""
CRM IQ agentdashboard scraper for the applicant + move-in pipelines.

Reuses rent_roll's persistent Playwright context (shared 2FA cookie).
For each of the 6 buckets in the Applicants tab: clicks the bucket, parses the
visible table, returns a list of row dicts. Caller (main.py) splits them into
applicant vs move-in pipelines and writes via sheets_writer.

Selectors are documented in applicants/selectors.md.
"""
from __future__ import annotations

import re
import time
from typing import Iterable

from playwright.sync_api import sync_playwright, Page, TimeoutError as PWTimeout

from rent_roll.crm_export import login as rr_login
from . import config


# CRM IQ IDs: p0XXXXXX = prospect (new applicant), r0XXXXXX = resident (renewal/transfer)
GUEST_CARD_RE = re.compile(r"\b([pr]\d{7})\b")


def _try_clear_agent_filter(page: Page) -> bool:
    """Click the X on the Agent chip if present."""
    selectors = [
        '[aria-label*="Agent"] button[aria-label*="lear"]',
        '[aria-label*="Agent"] [class*="close"]',
        ':text("Agent") >> xpath=.. >> button',
    ]
    for sel in selectors:
        try:
            el = page.locator(sel).first
            if el.is_visible(timeout=1000):
                el.click()
                page.wait_for_timeout(800)
                return True
        except Exception:
            continue
    try:
        page.locator('mat-chip:near(:text("Agent"))').first.locator("button").click(timeout=1500)
        page.wait_for_timeout(800)
        return True
    except Exception:
        return False


def _click_tab(page: Page, tab_text: str) -> bool:
    for sel in (
        f'role=tab[name=/{re.escape(tab_text)}/i]',
        f'[role="tab"]:has-text("{tab_text}")',
        f'button:has-text("{tab_text}")',
        f'text=/{re.escape(tab_text)}\\s*\\(/i',
    ):
        try:
            el = page.locator(sel).first
            if el.is_visible(timeout=1500):
                el.click()
                page.wait_for_timeout(1500)
                return True
        except Exception:
            continue
    return False


def _click_bucket(page: Page, label: str) -> bool:
    """
    Click a bucket row in the Applicants tab panel.

    Strategy: try the text node, then walk up to its clickable ancestor
    (button / li / [role=button]) and click that. Use force=True as last
    resort to bypass actionability gating that some Angular overlays trigger.
    """
    attempts = [
        # 1. Exact text matcher, plain click
        ("get_by_text exact", lambda: page.get_by_text(label, exact=True).first, {}),
        # 2. Same, but click the closest button/li ancestor
        ("get_by_text -> ancestor", lambda: page.get_by_text(label, exact=True).first
            .locator('xpath=ancestor::*[self::button or self::li or @role="button"][1]'), {}),
        # 3. Generic li:has-text
        ("li:has-text", lambda: page.locator(f'li:has-text("{label}")').first, {}),
        # 4. Force-click the text node
        ("force click text", lambda: page.get_by_text(label, exact=True).first, {"force": True}),
    ]
    for name, build, click_kw in attempts:
        try:
            el = build()
            if not el.is_visible(timeout=1500):
                continue
            el.scroll_into_view_if_needed(timeout=1500)
            el.click(**click_kw)
            page.wait_for_timeout(2200)
            return True
        except Exception as e:
            continue
    return False


def _extract_text(loc, default="") -> str:
    """Use inner_text (browser-style) for row-level reads so text_content's
    no-separator concatenation doesn't run "Email" into "p0931171"."""
    try:
        t = loc.inner_text()
        return (t or default).strip()
    except Exception:
        try:
            return (loc.text_content() or default).strip()
        except Exception:
            return default


def _strip_label(text: str, label: str) -> str:
    """Turn 'Move In : Jun 14, 2026' -> 'Jun 14, 2026'."""
    t = text.strip()
    if label in t:
        t = t.split(label, 1)[1]
    return t.lstrip(":").strip()


def _parse_row(row_locator) -> dict | None:
    """Parse one bucket-table row into a normalized dict."""
    full_text = _extract_text(row_locator)
    if not full_text:
        return None

    # Guest Card ID — primary key
    m = GUEST_CARD_RE.search(full_text)
    guest_card_id = m.group(0) if m else ""

    # Applicant name — button with selenium id starting personName
    name = ""
    try:
        name_btn = row_locator.locator('[data-selenium-id^="personName"]').first
        name = _extract_text(name_btn)
    except Exception:
        pass

    # Unit number / property / internal unit code.
    # The selenium-id suffix is the per-row index (property1, property2, ...),
    # so prefix-match to scope within the row.
    unit_number = ""
    unit_code = ""
    property_name = ""
    try:
        prop_cells = row_locator.locator('[data-selenium-id^="property"]').all()
        if prop_cells:
            unit_number = _extract_text(prop_cells[0])
        if len(prop_cells) > 1:
            property_name = _extract_text(prop_cells[1])
    except Exception:
        pass
    try:
        unit_code = _extract_text(row_locator.locator('[data-selenium-id^="unit"]').first)
    except Exception:
        pass

    # Dates
    move_in_date = ""
    vacant_date = ""
    available_date = ""
    try:
        move_in_date = _strip_label(
            _extract_text(row_locator.locator('[data-selenium-id^="ds-applicant-moveInDate"]').first),
            "Move In",
        )
    except Exception:
        pass
    try:
        vacant_date = _strip_label(
            _extract_text(row_locator.locator('[data-selenium-id^="ds-applicant-unitVacantDate"]').first),
            "Vacant",
        )
    except Exception:
        pass
    try:
        available_date = _strip_label(
            _extract_text(row_locator.locator('[data-selenium-id^="ds-applicant-unitAvailableDate"]').first),
            "Available",
        )
    except Exception:
        pass

    # App started/submitted — only present in some buckets; parse from text
    app_started = ""
    app_submitted = ""
    started_match = re.search(r"Started\s*:\s*([A-Za-z]{3} \d{1,2},?\s*\d{4})", full_text)
    if started_match:
        app_started = started_match.group(1).replace(",", "").strip()
    submitted_match = re.search(r"Submitted\s*:\s*([A-Za-z]{3} \d{1,2},?\s*\d{4})", full_text)
    if submitted_match:
        app_submitted = submitted_match.group(1).replace(",", "").strip()

    # Next Step — text of the last <td> in the row. Avoids fragile button
    # filtering (the View Applicant button's text content is the applicant's name).
    next_step = ""
    try:
        cells = row_locator.locator("td").all()
        if cells:
            next_step = _extract_text(cells[-1]).strip()
    except Exception:
        pass

    return {
        "guest_card_id": guest_card_id,
        "applicant_name": name,
        "unit_number": unit_number,
        "unit_code": unit_code,
        "property_name": property_name,
        "move_in_date": move_in_date,
        "vacant_date": vacant_date,
        "available_date": available_date,
        "app_started": app_started,
        "app_submitted": app_submitted,
        "next_step": next_step,
    }


def _first_row_signature(page: Page) -> str:
    """Used to detect that a bucket click actually re-rendered the table."""
    try:
        first = page.locator("table tbody tr").first
        if first.is_visible(timeout=1000):
            return _extract_text(first)[:200]
    except Exception:
        pass
    return ""


def _scrape_bucket(page: Page, bucket: str, prev_signature: str) -> tuple[list[dict], str]:
    """
    Click the bucket, verify the table actually changed (not a no-op click),
    parse all visible rows. Returns (rows, this_bucket_first_row_signature).
    """
    new_sig = prev_signature
    activated = False
    for attempt in (1, 2, 3):
        if not _click_bucket(page, bucket):
            print(f"[scraper] WARN attempt {attempt}: could not click bucket {bucket!r}")
            continue

        try:
            page.wait_for_load_state("networkidle", timeout=5000)
        except PWTimeout:
            pass
        page.wait_for_timeout(900)

        new_sig = _first_row_signature(page)
        # Two acceptance conditions:
        # (a) row signature differs from previous bucket's first row (table re-rendered)
        # (b) table is empty AND this is one of the legitimately-empty buckets
        if new_sig != prev_signature:
            activated = True
            break
        # If we suspect empty bucket: confirm by counting rows
        try:
            count = page.locator("table tbody tr").count()
            if count == 0:
                activated = True
                break
        except Exception:
            pass
        print(
            f"[scraper] WARN attempt {attempt}: bucket {bucket!r} table did not re-render "
            f"(first row still: {prev_signature[:60]!r})"
        )
        page.wait_for_timeout(900)

    if not activated:
        print(f"[scraper] ERROR could not switch to bucket {bucket!r}")
        _dbg_screenshot(page, f"no_switch_{bucket}")
        return [], new_sig

    rows = []
    try:
        page.wait_for_selector("table tbody tr", timeout=6000, state="visible")
    except PWTimeout:
        return rows, new_sig

    tr_locators = page.locator("table tbody tr").all()
    if tr_locators:
        first_text = _extract_text(tr_locators[0])[:200].replace("\n", " | ")
        print(f"[scraper]   first row sample: {first_text!r}")

    for tr in tr_locators:
        parsed = _parse_row(tr)
        if parsed and parsed["guest_card_id"]:
            parsed["bucket"] = bucket
            rows.append(parsed)
        elif parsed:
            # Row parsed but no guest card ID — print full text so we can see
            # whether the ID is missing in the DOM or just hidden somewhere
            full = _extract_text(tr).replace("\n", " | ")[:300]
            print(
                f"[scraper]   skipping row (no guest_card_id): "
                f"name={parsed.get('applicant_name')!r}  text={full!r}"
            )

    if not rows and tr_locators:
        _dbg_screenshot(page, f"parsed_zero_{bucket}")

    return rows, new_sig


def _dbg_screenshot(page: Page, label: str) -> None:
    safe = re.sub(r"\W+", "_", label)
    path = config.SCREENSHOT_DIR / f"applicants_{safe}_{int(time.time())}.png"
    try:
        page.screenshot(path=str(path), full_page=True)
        print(f"[scraper]   debug screenshot: {path.name}")
    except Exception:
        pass


def scrape_all(headless: bool = True) -> list[dict]:
    """Returns all rows across the 6 Applicants-tab buckets, with `bucket` field."""
    config.SCREENSHOT_DIR.mkdir(parents=True, exist_ok=True)
    config.BROWSER_STATE_DIR.mkdir(parents=True, exist_ok=True)

    all_rows: list[dict] = []

    with sync_playwright() as p:
        browser = p.chromium.launch_persistent_context(
            user_data_dir=str(config.BROWSER_STATE_DIR),
            headless=headless,
            accept_downloads=True,
            viewport={"width": 1920, "height": 1080},
        )
        page = browser.pages[0] if browser.pages else browser.new_page()
        page.set_default_timeout(config.PAGE_LOAD_TIMEOUT)

        try:
            print("[scraper] Logging in...")
            rr_login(page, headless=headless)

            print(f"[scraper] Navigating to {config.DASHBOARD_URL}")
            page.goto(config.DASHBOARD_URL, wait_until="domcontentloaded")
            page.wait_for_load_state("networkidle")
            page.wait_for_timeout(2000)

            print("[scraper] Clearing agent filter...")
            _try_clear_agent_filter(page)
            page.wait_for_timeout(1200)

            print("[scraper] Clicking Applicants tab...")
            if not _click_tab(page, "Applicants"):
                page.screenshot(
                    path=str(config.SCREENSHOT_DIR / f"scraper_no_applicants_tab_{int(time.time())}.png"),
                    full_page=True,
                )
                raise RuntimeError("Could not click Applicants tab")

            prev_sig = ""
            for bucket in config.ALL_BUCKETS:
                print(f"[scraper] Bucket: {bucket}")
                rows, prev_sig = _scrape_bucket(page, bucket, prev_sig)
                print(f"[scraper]   parsed {len(rows)} rows")
                all_rows.extend(rows)

            return all_rows

        finally:
            browser.close()
