"""
DAR CRM Scraper

Scrapes two CRM IQ reports:
1. Box Score Summary → Conversion Ratios tab → Shows, Applied, Approved, Denied, Cancels
2. Lead Stage Summary → drill-down into Call/Web Leads → source breakdown

Discovered selectors (Apr 2026):
  Box Score dates: #ycFilters-dateRange-startDate / endDate
  Lead Stage dates: #ycFilters-addNewFilter-dateRange-startDate / endDate
  Lead Stage Summary Type: already persists as "Property/First Contact Type"
  Drill-down: Activity Register Drill page with "Initial Source" column
"""

from datetime import date, datetime
from playwright.sync_api import Page, BrowserContext, TimeoutError as PlaywrightTimeout

from rent_roll import config as base_config
from rent_roll.crm_export import _screenshot
from . import config as dar_config


# ---------------------------------------------------------------------------
# Page zoom (shrink CRM content so nothing is cut off)
# ---------------------------------------------------------------------------

def _zoom_out(page: Page, zoom: float = 0.7):
    """Apply CSS zoom to shrink page content so all elements are reachable."""
    page.evaluate(f"document.body.style.zoom = '{zoom}'")
    page.wait_for_timeout(500)


# ---------------------------------------------------------------------------
# Property filter (shared)
# ---------------------------------------------------------------------------

def _set_property_filter(page: Page):
    """Set the Property autocomplete to the configured property."""
    already_set = page.evaluate("""() => {
        const input = document.querySelector('#ycFilters-property');
        if (!input) return false;
        const span = input.parentElement.querySelector('span.form-control-multi');
        return span && span.textContent.trim().length > 0;
    }""")
    if already_set:
        print("[dar] Property already selected.")
        return

    token = base_config.PROPERTY_SEARCH_TOKEN
    print(f"[dar] Setting property: {token}...")
    try:
        container = page.locator('#ycFilters-property').locator(
            'xpath=ancestor::div[contains(@class,"yca-value")]')
        container.first.click()
    except Exception:
        page.locator('#ycFilters-property').click()
    page.wait_for_timeout(500)
    page.locator('#ycFilters-property').fill(token)
    page.wait_for_timeout(1500)
    try:
        page.locator('.yca-list-item, .yca-option, .dropdown-item, '
                      f'li:has-text("{token}"), .yca-item').first.wait_for(
            state="visible", timeout=5000)
        page.locator('.yca-list-item, .yca-option, .dropdown-item, '
                      f'li:has-text("{token}"), .yca-item').first.click()
    except PlaywrightTimeout:
        page.keyboard.press("Enter")
    page.wait_for_timeout(1000)


def _fill_date(page: Page, selector: str, date_val: date):
    """Set a date input reliably across Yardi's Angular date pickers.

    The Box Score date inputs ignore plain page.fill() / page.keyboard.type() — the
    DOM updates but Angular's bound model doesn't, so the report keeps using the
    previous date range. The fix is to use the native HTMLInputElement.value
    setter and explicitly dispatch input/change/blur events that Angular's
    change detection actually listens to. Then read back to verify."""
    date_str = date_val.strftime("%m/%d/%Y")

    # JS direct-set with event dispatch (bypasses Angular's intercepted value setter)
    page.evaluate(
        """({sel, val}) => {
            const el = document.querySelector(sel);
            if (!el) return null;
            el.scrollIntoView();
            el.focus();
            const setter = Object.getOwnPropertyDescriptor(
                window.HTMLInputElement.prototype, 'value'
            ).set;
            setter.call(el, val);
            el.dispatchEvent(new Event('input', { bubbles: true }));
            el.dispatchEvent(new Event('change', { bubbles: true }));
            el.dispatchEvent(new Event('blur', { bubbles: true }));
            return el.value;
        }""",
        {"sel": selector, "val": date_str},
    )
    page.wait_for_timeout(400)

    # Verify the value committed. Yardi may reformat the display value
    # (e.g. "05/11/2026" -> "May 11, 2026"), so compare semantically by
    # parsing both strings back to a date.
    def _committed(input_str: str) -> bool:
        if not input_str:
            return False
        for fmt in ("%m/%d/%Y", "%B %d, %Y", "%b %d, %Y", "%m-%d-%Y", "%Y-%m-%d"):
            try:
                parsed = datetime.strptime(input_str.strip(), fmt).date()
                if parsed == date_val:
                    return True
            except ValueError:
                continue
        return False

    try:
        actual = page.locator(selector).input_value(timeout=2000)
    except Exception:
        actual = ""

    if not _committed(actual):
        print(f"[dar] JS set didn't stick for {selector} (got {actual!r}); falling back to keyboard.")
        try:
            inp = page.locator(selector)
            inp.click(timeout=3000)
            page.wait_for_timeout(200)
            page.keyboard.press("Escape")
            page.wait_for_timeout(200)
            inp.click(timeout=3000)
            page.keyboard.press("Control+a")
            page.wait_for_timeout(100)
            page.keyboard.type(date_str, delay=30)
            page.keyboard.press("Tab")
            page.wait_for_timeout(500)
            actual = inp.input_value()
        except (PlaywrightTimeout, Exception) as e:
            print(f"[dar] Keyboard fallback failed for {selector}: {e}")

    if not _committed(actual):
        # Fail loud — better than silently scraping last week's data again
        raise RuntimeError(
            f"Date field {selector} did not accept {date_str!r} (still {actual!r}). "
            f"This previously caused Box Score to silently scrape the wrong week."
        )
    print(f"[dar] Set date {selector}: {date_str} (verified, actual={actual!r})")


def _box_score_snapshot(page: Page) -> str:
    """Concatenate all currently-visible table cell text. Cheap fingerprint for
    detecting when the Conversion Ratios data has actually changed."""
    try:
        return page.evaluate("""
            () => {
                const cells = document.querySelectorAll('table td');
                return Array.from(cells)
                    .map(c => c.textContent.trim())
                    .join('|')
                    .slice(0, 6000);
            }
        """)
    except Exception:
        return ""


def _wait_for_box_score_settled(page: Page, pre_click: str = "",
                                  max_wait_seconds: int = 30) -> bool:
    """Returns True if data changed from pre_click (fresh fetch happened),
    False if the snapshot never changed (stale cache served, likely no-op)."""
    """Wait until the Box Score totals have (a) changed from the pre-click
    snapshot, and (b) been stable for 2 consecutive polls. Defends against:
      - Display click no-op (cached server response served instantly with
        old data → snapshot never changes from pre_click)
      - Slow recompute (totals change mid-poll → we wait for stability)

    Times out after max_wait_seconds and proceeds anyway."""
    import time as _time

    deadline = _time.time() + max_wait_seconds
    previous = pre_click
    saw_change = (pre_click == "")  # if we have nothing to compare against, treat as already-changed
    stable_count = 0

    while _time.time() < deadline:
        page.wait_for_timeout(1500)
        current = _box_score_snapshot(page)
        if not current:
            continue

        if not saw_change:
            if current != pre_click:
                saw_change = True
                stable_count = 0
                print("[dar] Box Score data changing — waiting to settle...")
            else:
                # Still showing pre-click data; keep waiting
                previous = current
                continue

        # After change has been seen, look for stability
        if current == previous:
            stable_count += 1
            if stable_count >= 2:
                elapsed = max_wait_seconds - (deadline - _time.time())
                print(f"[dar] Box Score settled after ~{elapsed:.1f}s.")
                return True
        else:
            stable_count = 0
        previous = current

    if not saw_change:
        print(f"[dar] WARN Box Score never refreshed from pre-Display state in "
              f"{max_wait_seconds}s — the Display click may have been a no-op "
              f"and data is likely STALE.")
        return False
    else:
        print(f"[dar] Box Score didn't fully settle after {max_wait_seconds}s — "
              f"proceeding anyway.")
        return True


def _click_display(page: Page):
    """Click Display via JS with retry (works even if button is off-screen)."""
    for attempt in range(3):
        page.keyboard.press("Escape")
        page.wait_for_timeout(1000)
        # Click away from any focused filter to close dropdowns
        page.mouse.click(400, 400)
        page.wait_for_timeout(500)
        clicked = page.evaluate("""() => {
            const btns = document.querySelectorAll('button');
            for (const btn of btns) {
                const text = btn.textContent.trim();
                if (text.includes('Display') && text.length < 20) {
                    btn.scrollIntoView();
                    if (btn.disabled) btn.disabled = false;
                    btn.click();
                    return true;
                }
            }
            return false;
        }""")
        if clicked:
            page.wait_for_load_state("networkidle")
            page.wait_for_timeout(5000)
            print("[dar] Report displayed.")
            return
    print("[dar] Display button not found after 3 attempts.")


# ---------------------------------------------------------------------------
# Box Score Summary
# ---------------------------------------------------------------------------

def scrape_box_score(page: Page, from_date: date, to_date: date) -> dict:
    """
    Navigate to Box Score, set filters, scrape:
    - Conversion Ratios table (all tabs are in DOM) for Shows/Applied/Approved/Denied/Cancels
    - Dashboard cards for Move In/Out and Traffic
    """
    report_url = base_config.CRM_BASE_URL + dar_config.BOX_SCORE_PATH
    print(f"[dar] Navigating to Box Score: {report_url}")
    page.goto(report_url, wait_until="domcontentloaded")
    page.wait_for_load_state("networkidle")
    page.wait_for_timeout(3000)
    _zoom_out(page)
    _screenshot(page, "dar_01_box_score_page")

    _set_property_filter(page)
    _fill_date(page, "#ycFilters-dateRange-startDate", from_date)
    _fill_date(page, "#ycFilters-dateRange-endDate", to_date)
    _click_display(page)
    _screenshot(page, "dar_02_box_score_displayed")

    # Scrape dashboard cards (Resident Activity + Traffic)
    cards = _scrape_cards(page)

    # Scrape ALL tables (including hidden Conversion Ratios tab)
    all_tables = _scrape_all_tables(page)

    return _parse_box_score(cards, all_tables)


def scrape_box_score_daily(page: Page, context: BrowserContext,
                           week_start: date, to_date: date) -> list[dict]:
    """
    Scrape Box Score for the full week, then drill into Conversion Ratios
    numbers (Shows, Applied, Approved, Denied, Cancels) to get per-day counts.
    Returns a list of daily dicts (index 0 = Monday, etc.).
    """
    from datetime import timedelta

    report_url = base_config.CRM_BASE_URL + dar_config.BOX_SCORE_PATH

    # Critical: Yardi's Box Score (especially the Conversion Ratios tab) keeps
    # cached data across same-session reloads. A simple page.reload() doesn't
    # fully unmount the Angular component, so date-filter changes can be
    # silently ignored and we get stale totals. The reliable fix is to fully
    # leave the route (about:blank) and come back — that re-bootstraps the
    # component with a clean state.
    print(f"[dar] Fresh navigate to Box Score (about:blank -> {report_url})")
    try:
        page.goto("about:blank")
    except Exception:
        pass
    page.wait_for_timeout(500)
    page.goto(report_url, wait_until="domcontentloaded")
    page.wait_for_load_state("networkidle")
    page.wait_for_timeout(3000)

    _zoom_out(page)
    _screenshot(page, "dar_01_box_score_page")

    _set_property_filter(page)
    _ensure_summary_type(page)
    _fill_date(page, "#ycFilters-dateRange-startDate", week_start)
    _fill_date(page, "#ycFilters-dateRange-endDate", to_date)

    # Snapshot pre-Display state so we can wait for it to actually change.
    # If Display click is a no-op (cache served instantly), the snapshot
    # won't change and we get back False — at which point we retry the whole
    # navigate+fill+display flow with a longer wait.
    pre_click = _box_score_snapshot(page)
    _click_display(page)
    refreshed = _wait_for_box_score_settled(page, pre_click=pre_click)

    if not refreshed:
        print("[dar] Stale cache detected — retrying with full re-navigate...")
        try:
            page.goto("about:blank")
        except Exception:
            pass
        page.wait_for_timeout(2000)
        page.goto(report_url, wait_until="domcontentloaded")
        page.wait_for_load_state("networkidle")
        page.wait_for_timeout(4000)
        _zoom_out(page)
        _set_property_filter(page)
        _ensure_summary_type(page)
        _fill_date(page, "#ycFilters-dateRange-startDate", week_start)
        _fill_date(page, "#ycFilters-dateRange-endDate", to_date)
        pre_click = _box_score_snapshot(page)
        _click_display(page)
        # Give the retry a more generous settle window
        refreshed = _wait_for_box_score_settled(page, pre_click=pre_click,
                                                  max_wait_seconds=45)
        if not refreshed:
            print("[dar] WARN Stale cache persisted on retry. Data may still be "
                  "wrong — check the tracker cross-check warning at end of run.")

    _screenshot(page, "dar_02_box_score_displayed")

    # NOW switch to the Conversion Ratios tab (after Display has fetched
    # fresh data for all tabs). Switching tabs before Display caused the
    # data extraction to read a partially-loaded table layout.
    try:
        tab = page.locator('a.nav-link:has-text("Conversion Ratios")').first
        tab.wait_for(state="visible", timeout=5000)
        tab.click()
        page.wait_for_timeout(2500)
        print("[dar] Clicked Conversion Ratios tab.")
    except PlaywrightTimeout:
        print("[dar] Conversion Ratios tab not found.")
    _screenshot(page, "dar_03_conversion_ratios")

    # Get column indices and cell values from the property row
    cell_info = page.evaluate("""() => {
        const pane = document.querySelector('.tab-pane.active.show') ||
                     document.querySelector('.tab-pane.active');
        if (!pane) return null;
        const table = pane.querySelector('table');
        if (!table) return null;

        const thRow = table.querySelector('tr');
        if (!thRow) return null;
        const headers = Array.from(thRow.querySelectorAll('th'))
            .map(th => th.textContent.trim().toLowerCase());

        // Find property row index (among all tr)
        const allRows = Array.from(table.querySelectorAll('tr'));
        let syncRowIdx = -1;
        for (let i = 0; i < allRows.length; i++) {
            const cells = allRows[i].querySelectorAll('td');
            if (cells.length > 0 && cells[0].textContent.trim().toLowerCase().includes('sync')) {
                syncRowIdx = i;
                break;
            }
        }

        const colMap = {};
        headers.forEach((h, i) => colMap[h] = i);

        // Get values for each metric
        const metrics = {};
        const wanted = ['show', 'applied', 'approved', 'denied', 'cancels'];
        const syncCells = syncRowIdx >= 0 ? allRows[syncRowIdx].querySelectorAll('td') : [];
        for (const m of wanted) {
            const idx = colMap[m];
            if (idx !== undefined && idx < syncCells.length) {
                const val = parseInt(syncCells[idx].textContent.trim()) || 0;
                metrics[m] = {col: idx, val: val};
            }
        }
        return {syncRowIdx, metrics, headerCount: headers.length};
    }""")
    print(f"[dar] Conversion Ratios: {cell_info}")

    # Build per-day data by clicking each non-zero metric cell
    num_days = (to_date - week_start).days + 1
    daily = [{
        "tours": 0, "applied": 0, "approved": 0,
        "denied": 0, "cancelled": 0, "apps_received": 0,
    } for _ in range(num_days)]

    metric_map = {
        "show": "tours",
        "applied": "applied",
        "approved": "approved",
        "denied": "denied",
        "cancels": "cancelled",
    }

    if cell_info and cell_info.get("metrics"):
        for crm_key, dar_key in metric_map.items():
            info = cell_info["metrics"].get(crm_key)
            if not info or info["val"] == 0:
                print(f"[dar] '{crm_key}' = 0, skipping drill-down.")
                continue

            col_idx = info["col"]
            print(f"[dar] Clicking '{crm_key}' ({info['val']}) for drill-down...")

            # Click the cell in the property row to open drill-down
            counts = _click_cell_drilldown(
                page, context, cell_info["syncRowIdx"], col_idx,
                crm_key, week_start)

            for day_idx, count in counts.items():
                if day_idx < len(daily):
                    daily[day_idx][dar_key] = count

            # Modal closed, still on Conversion Ratios tab — ready for next metric

    # Set apps_received = applied for each day
    for d in daily:
        d["apps_received"] = d["applied"]

    # Sanity check: cross-validate today's Applied count against the
    # independent applicants tracker. If the tracker has applications
    # dated today that Box Score doesn't show, the Box Score's aggregate
    # was probably stale — warn loudly so we know.
    today = date.today()
    today_idx = (today - week_start).days
    if 0 <= today_idx < num_days:
        tracker_apps_today = _count_tracker_apps_for_date(today)
        box_score_apps_today = daily[today_idx]["applied"]
        if tracker_apps_today > box_score_apps_today:
            print(
                f"[dar] WARNING: applicants tracker shows {tracker_apps_today} "
                f"application(s) dated {today} but Box Score reports "
                f"{box_score_apps_today}. Box Score aggregate may still be "
                f"caching — recommend re-running DAR later or checking CRM."
            )

    for i, d in enumerate(daily):
        if i < num_days:
            day_date = week_start + timedelta(days=i)
            name = dar_config.DAY_NAMES[day_date.weekday()]
            print(f"[dar] {name} {day_date.strftime('%m/%d')}: "
                  f"Shows={d['tours']} Applied={d['applied']} "
                  f"Approved={d['approved']} Denied={d['denied']} "
                  f"Cancelled={d['cancelled']}")

    return daily


def _count_tracker_apps_for_date(target_date: date) -> int:
    """Count how many applications in our applicants tracker have Application
    Date matching target_date. Used to cross-validate Box Score's stale-cache
    risk — the tracker scrapes the agent dashboard every 30 minutes from an
    independent CRM source, so it's not subject to the Box Score cache."""
    try:
        import gspread
        from rent_roll import config as base_config
        gc = gspread.service_account(filename=str(base_config.GOOGLE_CREDENTIALS_PATH))
        ss = gc.open_by_key(base_config.TRACKER_SHEET_ID)
        ws = ss.worksheet(base_config.TRACKER_APPLICATIONS_WORKSHEET)
        rows = ws.get_all_records()
        target_strs = (
            target_date.strftime("%b %d %Y"),
            target_date.strftime("%b %d, %Y"),
            target_date.strftime("%m/%d/%Y"),
            target_date.strftime("%Y-%m-%d"),
        )
        count = 0
        for r in rows:
            app_date = str(r.get("Application Date", "")).strip()
            if app_date and any(s in app_date for s in target_strs):
                count += 1
        return count
    except Exception as e:
        print(f"[dar] (tracker cross-check unavailable: {e})")
        return 0


def _click_cell_drilldown(page: Page, context: BrowserContext,
                          row_idx: int, col_idx: int,
                          label: str, week_start: date) -> dict[int, int]:
    """
    Click a cell in the Conversion Ratios table (by row/col index),
    scrape dates from the drill-down page that appears, count by day.
    Returns {day_index: count}.
    """
    from datetime import timedelta

    # Click the button INSIDE the cell to open the Traffic Detail modal
    page.evaluate("""(args) => {
        const pane = document.querySelector('.tab-pane.active.show') ||
                     document.querySelector('.tab-pane.active');
        const table = pane.querySelector('table');
        const rows = table.querySelectorAll('tr');
        const row = rows[args.row];
        const cell = row.querySelectorAll('td')[args.col];
        const btn = cell.querySelector('button.btn-link, button');
        if (btn) btn.click();
        else cell.click();
    }""", {"row": row_idx, "col": col_idx})

    # Wait for modal to appear
    page.wait_for_timeout(3000)
    target = page

    _screenshot(target, f"dar_drill_{label}")

    # Scrape dates from the modal's table
    dates = target.evaluate(r"""() => {
        const dates = [];
        // Search all tables — the modal table is typically the last one
        const allTables = document.querySelectorAll('table');
        for (const table of allTables) {
            const rows = table.querySelectorAll('tr');
            let dateCol = -1;
            for (const row of rows) {
                const cells = Array.from(row.querySelectorAll('td, th'));
                const texts = cells.map(c => c.textContent.trim());
                if (dateCol < 0) {
                    const idx = texts.findIndex(t => t === 'Date' || t === 'Event Date');
                    if (idx >= 0) { dateCol = idx; continue; }
                }
                if (dateCol >= 0 && dateCol < texts.length) {
                    const d = texts[dateCol].trim();
                    if (d && /\d+\/\d+\/\d+/.test(d) && !d.includes('Count')) {
                        dates.push(d);
                    }
                }
            }
            if (dates.length > 0) break;
        }
        return dates;
    }""")

    print(f"[dar]   Found {len(dates)} entries for '{label}': {dates[:5]}")

    # Count by day index, and separately track how many fell OUTSIDE the requested
    # week — that's the smoking gun for a silent date-filter failure.
    counts = {}
    out_of_range = 0
    for d_str in dates:
        try:
            parts = d_str.split("/")
            entry_date = date(int(parts[2]), int(parts[0]), int(parts[1]))
            day_idx = (entry_date - week_start).days
            if 0 <= day_idx < 7:
                counts[day_idx] = counts.get(day_idx, 0) + 1
            else:
                out_of_range += 1
        except (ValueError, IndexError):
            continue

    if dates and out_of_range == len(dates):
        # Every entry is outside the requested week — the date filter never
        # committed and the report served a cached/default range. Fail loudly.
        raise RuntimeError(
            f"All {len(dates)} '{label}' drill-down entries fall outside the "
            f"requested week starting {week_start}. Sample dates: {dates[:5]}. "
            f"This means the Box Score date filter silently failed."
        )

    # Close the modal by clicking the X button visible in the overlay
    try:
        # The modal has a visible X close button at the top right
        close = page.locator('.modal-header button.close, '
                              '.modal button[aria-label="Close"], '
                              'button.btn-close').first
        close.wait_for(state="visible", timeout=3000)
        close.click()
    except PlaywrightTimeout:
        # Fallback: press Escape or click the backdrop
        page.keyboard.press("Escape")
    page.wait_for_timeout(1500)
    # Verify modal is gone
    page.evaluate("""() => {
        const modal = document.querySelector('.modal.show');
        if (modal) modal.classList.remove('show');
    }""")

    return counts


def _scrape_drilldown_dates(context: BrowserContext, url: str, label: str,
                             week_start: date, to_date: date) -> dict[int, int]:
    """
    Open a Conversion Ratios drill-down URL, scrape dates from entries,
    and count how many fall on each day of the week.
    Returns {day_index: count} where day_index 0 = Monday of week_start.
    """
    from datetime import timedelta
    import re

    print(f"[dar] Drilling into '{label}'...")
    new_page = context.new_page()
    try:
        new_page.goto(url, wait_until="domcontentloaded")
        new_page.wait_for_load_state("networkidle")
        new_page.wait_for_timeout(3000)
        _screenshot(new_page, f"dar_drill_{label}")

        # Scrape all dates from the drill-down table
        dates = new_page.evaluate("""() => {
            const dates = [];
            const rows = document.querySelectorAll('table tr');
            let dateCol = -1;

            for (const row of rows) {
                const cells = Array.from(row.querySelectorAll('td, th'));
                const texts = cells.map(c => c.textContent.trim());

                // Find date column header
                if (dateCol < 0) {
                    for (let i = 0; i < texts.length; i++) {
                        const t = texts[i].toLowerCase();
                        if (t.includes('date') && !t.includes('move') && !t.includes('expected')) {
                            dateCol = i;
                            break;
                        }
                    }
                    continue;
                }

                // Data row
                if (dateCol < texts.length) {
                    const d = texts[dateCol].trim();
                    if (d && d.match(/\\d+\\/\\d+\\/\\d+/)) {
                        dates.push(d);
                    }
                }
            }
            return dates;
        }""")

        print(f"[dar]   Found {len(dates)} entries for '{label}'")

        # Count by day index
        counts = {}
        for d_str in dates:
            try:
                parts = d_str.split("/")
                entry_date = date(int(parts[2]), int(parts[0]), int(parts[1]))
                day_idx = (entry_date - week_start).days
                if 0 <= day_idx < 7:
                    counts[day_idx] = counts.get(day_idx, 0) + 1
            except (ValueError, IndexError):
                continue

        return counts
    finally:
        new_page.close()


def _parse_conversion_ratios(all_rows: list[list[str]]) -> dict:
    """Extract Shows/Applied/Approved/Denied/Cancels from Conversion Ratios table."""
    result = {
        "tours": 0, "applied": 0, "approved": 0,
        "denied": 0, "cancelled": 0, "apps_received": 0,
    }
    for i, row in enumerate(all_rows):
        row_lower = [c.lower().strip() for c in row]
        if "show" in row_lower and "applied" in row_lower and "approved" in row_lower:
            header = {c.lower().strip(): idx for idx, c in enumerate(row)}
            for data_row in all_rows[i + 1:]:
                first = data_row[0].lower().strip() if data_row else ""
                if "sync" in first or first == "total":
                    result["tours"] = _safe_int(data_row, header.get("show", -1))
                    result["applied"] = _safe_int(data_row, header.get("applied", -1))
                    result["approved"] = _safe_int(data_row, header.get("approved", -1))
                    result["denied"] = _safe_int(data_row, header.get("denied", -1))
                    result["cancelled"] = _safe_int(data_row, header.get("cancels", -1))
                    result["apps_received"] = result["applied"]
                    if "sync" in first:
                        break
            break
    return result


def _scrape_cards(page: Page) -> dict:
    """Extract label-value pairs from dashboard cards."""
    return page.evaluate("""() => {
        const cards = {};
        document.querySelectorAll('.selectable-tile').forEach(tile => {
            const text = tile.textContent;
            if (text.includes('Resident Activity')) {
                cards.resident = text;
            } else if (text.includes('Traffic')) {
                cards.traffic = text;
            }
        });
        return cards;
    }""")


def _parse_card_values(text: str, labels: list[str]) -> dict[str, int]:
    """Parse 'Move In  3  Move Out  0  ...' text into {label: value}."""
    result = {}
    import re
    for label in labels:
        pattern = re.escape(label) + r'\s+(\d+)'
        match = re.search(pattern, text, re.IGNORECASE)
        if match:
            result[label] = int(match.group(1))
    return result


def _scrape_all_tables(page: Page) -> list[list[str]]:
    """Extract all table rows from the page (including hidden tab panes)."""
    return page.evaluate("""() => {
        const rows = [];
        document.querySelectorAll('table tr').forEach(tr => {
            const cells = Array.from(tr.querySelectorAll('td, th'))
                .map(c => c.textContent.trim());
            if (cells.length > 0) rows.push(cells);
        });
        return rows;
    }""")


def _parse_box_score(cards: dict, all_rows: list[list[str]]) -> dict:
    """Parse Box Score data from cards + all table rows."""
    result = {
        "tours": 0, "applied": 0, "approved": 0,
        "denied": 0, "cancelled": 0,
        "move_ins": 0, "move_outs": 0, "apps_received": 0,
    }

    # Parse dashboard cards
    if "resident" in cards:
        vals = _parse_card_values(cards["resident"],
                                  ["Move In", "Move Out", "Notice", "Cancel Notice", "Renewal"])
        result["move_ins"] = vals.get("Move In", 0)
        result["move_outs"] = vals.get("Move Out", 0)
        print(f"[dar] Resident Activity card: {vals}")

    if "traffic" in cards:
        vals = _parse_card_values(cards["traffic"],
                                  ["Web", "Call", "Walk-in", "Email", "Text", "Chat"])
        result["traffic"] = vals
        print(f"[dar] Traffic card: {vals}")

    # Find Conversion Ratios table by matching column headers
    # Columns: Name, Calls, Walk In, Email, Other, Text, Web, Chat,
    #          Unique First Contact, Show, Applied, Approved, ...Denied, Cancels...
    for i, row in enumerate(all_rows):
        row_lower = [c.lower().strip() for c in row]
        if "show" in row_lower and "applied" in row_lower and "approved" in row_lower:
            # Found the Conversion Ratios header
            header = {c.lower().strip(): idx for idx, c in enumerate(row)}
            # Find data row (next rows after header)
            for data_row in all_rows[i + 1:]:
                first = data_row[0].lower().strip() if data_row else ""
                if "sync" in first or "total" == first:
                    result["tours"] = _safe_int(data_row, header.get("show", -1))
                    result["applied"] = _safe_int(data_row, header.get("applied", -1))
                    result["approved"] = _safe_int(data_row, header.get("approved", -1))
                    result["denied"] = _safe_int(data_row, header.get("denied", -1))
                    result["cancelled"] = _safe_int(data_row, header.get("cancels", -1))
                    result["apps_received"] = result["applied"]

                    if "sync" in first:
                        break  # Prefer property row over Total
            break

    print(f"[dar] Box Score parsed: {result}")
    return result


def _safe_int(row: list[str], idx: int) -> int:
    """Safely extract int from row at index."""
    if idx < 0 or idx >= len(row):
        return 0
    try:
        return int(float(row[idx].replace(",", "").replace("%", "").strip()))
    except (ValueError, AttributeError):
        return 0


# ---------------------------------------------------------------------------
# Lead Stage Summary + Drill-down
# ---------------------------------------------------------------------------

def scrape_lead_stage(page: Page, context: BrowserContext,
                      from_date: date, to_date: date) -> dict:
    """
    Navigate to Lead Stage Summary, set filters, display report.
    Then drill into Call and Web rows to get lead source breakdowns.
    """
    report_url = base_config.CRM_BASE_URL + dar_config.LEAD_STAGE_PATH
    print(f"[dar] Navigating to Lead Stage: {report_url}")
    page.goto(report_url, wait_until="domcontentloaded")
    page.wait_for_load_state("networkidle")
    page.wait_for_timeout(5000)
    _zoom_out(page)
    _screenshot(page, "dar_04_lead_stage_page")

    # Filters: Property, Summary Type, Show Rows Without Activity, Dates
    _set_property_filter(page)
    page.keyboard.press("Escape")
    page.wait_for_timeout(500)
    _ensure_summary_type(page, required_text="First Contact")
    page.keyboard.press("Escape")
    page.wait_for_timeout(500)
    _fill_date(page, "#ycFilters-addNewFilter-dateRange-startDate", from_date)
    _fill_date(page, "#ycFilters-addNewFilter-dateRange-endDate", to_date)
    page.wait_for_timeout(1000)
    _screenshot(page, "dar_05_lead_stage_filters")
    _click_display(page)
    page.wait_for_timeout(3000)
    _screenshot(page, "dar_06_lead_stage_displayed")

    # Extract drill-down hrefs for Call and Web rows
    drilldown_urls = page.evaluate("""() => {
        const urls = {};
        document.querySelectorAll('table tr').forEach(tr => {
            const cells = tr.querySelectorAll('td');
            if (cells.length > 2) {
                const contactType = cells[1]?.textContent?.trim();
                if (contactType === 'Call' || contactType === 'Web') {
                    const link = cells[2]?.querySelector('a');
                    if (link) urls[contactType] = link.href;
                }
            }
        });
        return urls;
    }""")
    print(f"[dar] Drill-down URLs: {list(drilldown_urls.keys())}")

    # Scrape Call drill-down (Phone lead sources)
    phone_sources = {}
    if "Call" in drilldown_urls:
        phone_sources = _scrape_drilldown_sources(page, context, drilldown_urls["Call"], "Call")
    else:
        print("[dar] No Call row found in Lead Stage.")

    # Scrape Web drill-down (Electronic lead sources)
    electronic_sources = {}
    if "Web" in drilldown_urls:
        electronic_sources = _scrape_drilldown_sources(page, context, drilldown_urls["Web"], "Web")
    else:
        print("[dar] No Web row found in Lead Stage.")

    result = {
        "electronic": _map_sources_to_categories(electronic_sources),
        "phone": _map_sources_to_categories(phone_sources),
        "by_type": {"Call": phone_sources, "Web": electronic_sources},
    }

    print(f"[dar] Electronic sources: {result['electronic']}")
    print(f"[dar] Phone sources: {result['phone']}")
    return result


def _ensure_summary_type(page: Page, required_text: str | None = None):
    """
    Ensure Summary Type ng-select has a value.
    If required_text is given, look for that option; otherwise select the first option.
    """
    current = page.evaluate("""() => {
        const ns = document.querySelector('#ycFilters-addNewFilter-summaryType')
            ?.closest('ng-select');
        const val = ns?.querySelector('.ng-value-label');
        return val?.textContent?.trim() || '';
    }""")

    if current and current != "--- Select ---":
        if required_text is None or required_text.lower() in current.lower():
            print(f"[dar] Summary Type already set: {current}")
            return

    target = required_text or "first available option"
    print(f"[dar] Setting Summary Type ({target})...")
    container = page.locator('#ycFilters-addNewFilter-summaryType').locator(
        'xpath=ancestor::ng-select')
    try:
        container.first.click()
        page.wait_for_timeout(1000)
        if required_text:
            option = page.locator(
                f'.ng-dropdown-panel .ng-option:has-text("{required_text}")').first
        else:
            option = page.locator('.ng-dropdown-panel .ng-option').first
        option.wait_for(state="visible", timeout=5000)
        option.click()
        print("[dar] Selected Summary Type.")
    except PlaywrightTimeout:
        print("[dar] Could not select Summary Type.")
    page.wait_for_timeout(500)


def _scrape_drilldown_sources(page: Page, context: BrowserContext,
                               url: str, label: str) -> dict[str, int]:
    """
    Open a drill-down URL in a new tab, scrape the 'Initial Source' column,
    count leads by source, close tab.
    """
    print(f"[dar] Opening {label} drill-down...")
    new_page = context.new_page()
    try:
        new_page.goto(url, wait_until="domcontentloaded")
        new_page.wait_for_load_state("networkidle")
        new_page.wait_for_timeout(3000)
        _screenshot(new_page, f"dar_drilldown_{label.lower()}")

        # Find the "Initial Source" column and count values
        sources = new_page.evaluate("""() => {
            const counts = {};
            const rows = document.querySelectorAll('table tr');
            let sourceCol = -1;

            for (const row of rows) {
                const cells = Array.from(row.querySelectorAll('td, th'));
                const texts = cells.map(c => c.textContent.trim());

                // Find header row with "Initial Source"
                if (sourceCol < 0) {
                    const idx = texts.findIndex(t => t.toLowerCase().includes('initial source'));
                    if (idx >= 0) { sourceCol = idx; continue; }
                }

                // Data row - count the source
                if (sourceCol >= 0 && sourceCol < texts.length) {
                    const src = texts[sourceCol].trim();
                    if (src && !src.includes('Total') && !src.includes('Properties:')) {
                        counts[src] = (counts[src] || 0) + 1;
                    }
                }
            }
            return counts;
        }""")

        print(f"[dar] {label} sources: {sources}")
        return sources
    finally:
        new_page.close()


def _map_sources_to_categories(raw_sources: dict[str, int]) -> dict[str, int]:
    """Map CRM source names to our 6 fixed categories."""
    result = {src: 0 for src in dar_config.LEAD_SOURCES}
    for source, count in raw_sources.items():
        category = _map_to_lead_source(source)
        result[category] += count
    return result


def _map_to_lead_source(label: str) -> str:
    """Map a CRM 'Initial Source' value to one of our fixed lead source categories."""
    ll = label.lower()
    if "apartments.com" in ll or "apartmentguide" in ll or "apartment guide" in ll:
        return "Apartments.com"
    if "zillow" in ll or "hotpad" in ll or "trulia" in ll:
        return "Zillow"
    if "ldr" in ll or "lgir" in ll or "lease direct" in ll:
        return "LDR"
    if "google" in ll:
        return "Google Paid"
    if "property" in ll and ("web" in ll or "site" in ll):
        return "Property Website"
    if "website" in ll or "site" in ll:
        return "Property Website"
    return "Other"
