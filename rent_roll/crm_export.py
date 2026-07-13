"""
CRM IQ Rent Roll Export Module

Uses Playwright to automate:
1. Login to CRM IQ (with 2FA support via persistent browser session)
2. Navigate to Rent Roll report
3. Export the report as CSV/Excel

First run: visible browser, user enters 2FA code, "Remember device" saves session.
Subsequent runs: headless, saved cookies skip 2FA for 7 days.
"""

import time
from pathlib import Path
from playwright.sync_api import sync_playwright, TimeoutError as PlaywrightTimeout

from . import config

# Persistent browser state directory (saves cookies/session between runs)
BROWSER_STATE_DIR = config.PROJECT_ROOT / ".browser_state"


def run_export(headless: bool = True) -> Path | None:
    """
    Full export pipeline: launch browser -> login -> navigate -> export -> return file path.
    Uses persistent browser context to maintain 2FA session across runs.
    Returns the path to the downloaded file, or None on failure.
    """
    config.DOWNLOAD_DIR.mkdir(parents=True, exist_ok=True)
    config.SCREENSHOT_DIR.mkdir(parents=True, exist_ok=True)
    BROWSER_STATE_DIR.mkdir(parents=True, exist_ok=True)

    with sync_playwright() as p:
        browser = p.chromium.launch_persistent_context(
            user_data_dir=str(BROWSER_STATE_DIR),
            headless=headless,
            accept_downloads=True,
            viewport={"width": 1920, "height": 1080},
        )
        page = browser.pages[0] if browser.pages else browser.new_page()
        page.set_default_timeout(config.PAGE_LOAD_TIMEOUT)

        try:
            # Step 1: Login (handles 2FA)
            print("[rent_roll] Logging into CRM IQ...")
            login(page, headless=headless)
            print("[rent_roll] Login successful - dashboard loaded.")

            # Step 2: Navigate to Rent Roll
            print("[rent_roll] Navigating to Rent Roll report...")
            navigate_to_rent_roll(page)
            print("[rent_roll] Report page loaded.")

            # Step 3: Export
            print("[rent_roll] Exporting report...")
            file_path = export_report(page)
            print(f"[rent_roll] Export complete: {file_path}")

            return file_path

        except PlaywrightTimeout as e:
            _screenshot(page, "timeout_error")
            print(f"[rent_roll] ERROR: Timeout - {e}")
            print(f"[rent_roll] Screenshots saved to {config.SCREENSHOT_DIR}")
            return None

        except Exception as e:
            _screenshot(page, "unexpected_error")
            print(f"[rent_roll] ERROR: {e}")
            print(f"[rent_roll] Screenshots saved to {config.SCREENSHOT_DIR}")
            return None

        finally:
            browser.close()


def login(page, headless: bool = True):
    """
    Navigate to CRM IQ and authenticate.
    Handles:
    - Already authenticated (cookies from previous run)
    - Username/password entry
    - 2FA verification code (pauses for user input if in visible mode)
    """
    page.goto(config.CRM_URL, wait_until="domcontentloaded")
    page.wait_for_load_state("networkidle")
    _screenshot(page, "01_initial_page")

    # Yardi sometimes parks us on a "Database Selection" page after a session
    # timeout — auto-dismiss before any other detection runs.
    if _is_database_selection(page):
        _handle_database_selection(page)

    # Check if we landed on the dashboard (session cookies still valid)
    if _is_dashboard(page):
        print("[rent_roll] Session active from saved cookies - skipping login.")
        return

    # Level 2: after the CRM URL's Level-1 DB selection, the CRM IQ module may
    # redirect to its OWN voyagerselection (crmiqnet/content2/voyagerselection).
    # _is_dashboard() returns False here (we're on voyagerselection, not a dashboard),
    # so handle Level 2 before falling through to 2FA / credential filling.
    current_url = (page.url or "").lower()
    if "voyagerselection" in current_url:
        print("[rent_roll] Level 2 CRM IQ voyagerselection appeared after initial auth — "
              "handling directly.")
        _handle_database_selection(page)

    # If DB selection is STILL showing after both Level-1 and Level-2 handling,
    # that's a genuine failure — bail out with a clear message.
    if _is_database_selection(page):
        _screenshot(page, "db_selection_stuck")
        raise Exception(
            "DB selection modal did not close after Level-1 and Level-2 attempts. "
            "Run with --visible --dry-run to manually select role/database and save session."
        )

    # Check if we're on the 2FA page (session remembered credentials but not device)
    if _is_2fa_page(page):
        _handle_2fa(page, headless)
        return

    # We're on the login page - fill credentials
    username_field = page.locator(config.CRM_SELECTORS["login_username"]).first
    username_field.wait_for(state="visible", timeout=config.LOGIN_TIMEOUT)
    username_field.fill(config.CRM_USERNAME)

    password_field = page.locator(config.CRM_SELECTORS["login_password"]).first
    password_field.fill(config.CRM_PASSWORD)

    _screenshot(page, "02_credentials_filled")

    submit_btn = page.locator(config.CRM_SELECTORS["login_submit"]).first
    submit_btn.click()

    page.wait_for_load_state("networkidle")
    _screenshot(page, "03_post_credentials")

    # Database Selection can also appear here after re-auth
    if _is_database_selection(page):
        _handle_database_selection(page)

    # After credential submission, we may land on 2FA page or dashboard
    if _is_2fa_page(page):
        _handle_2fa(page, headless)
    elif _is_dashboard(page):
        return
    else:
        _screenshot(page, "03_unexpected_post_login")
        raise Exception(
            "Unexpected page after login. Check screenshots/03_unexpected_post_login_*.png"
        )


def _handle_2fa(page, headless: bool):
    """
    Handle the 2FA verification code page.
    - Checks 'Remember this device for 7 days'
    - In visible mode: waits for user to enter code and click SUBMIT
    - In headless mode: raises an error (user must do a visible run first)
    """
    print("[rent_roll] 2FA verification required.")

    if headless:
        raise Exception(
            "2FA code required but running in headless mode. "
            "Run with --visible first to enter the code and save the session: "
            "python -m rent_roll.main --visible --dry-run"
        )

    # Check the "Remember this device for 7 days" checkbox
    remember_checkbox = page.locator('input[type="checkbox"]').first
    try:
        remember_checkbox.wait_for(state="visible", timeout=3000)
        if not remember_checkbox.is_checked():
            remember_checkbox.check()
            print("[rent_roll] Checked 'Remember this device for 7 days'.")
    except PlaywrightTimeout:
        pass

    # Wait for user to enter the code and click SUBMIT
    print("")
    print("  *** CHECK YOUR PHONE ***")
    print("  Enter the verification code in the browser window.")
    print("  Then click SUBMIT.")
    print("  Role and database selection will be handled automatically after you submit.")
    print("  Waiting for login to complete...")
    print("")

    # Wait up to 5 minutes for the user to complete 2FA
    _wait_for_dashboard_after_2fa(page, timeout=300000)
    _screenshot(page, "04_post_2fa_dashboard")
    print("[rent_roll] 2FA complete. Session saved for 7 days.")


def navigate_to_rent_roll(page):
    """
    Navigate directly to the Unit Vacancy report page via URL,
    then configure filters (property, date) and display the report.
    """
    _screenshot(page, "05_dashboard")

    report_url = config.CRM_BASE_URL + "/crmiqnet/content2/reports/unitvacancy"

    # Try direct URL first (fastest when role/session permits it)
    print(f"[rent_roll] Navigating to: {report_url} (direct)")
    page.goto(report_url, wait_until="domcontentloaded")
    page.wait_for_load_state("networkidle")
    page.wait_for_timeout(3000)

    if "unitvacancy" not in (page.url or "").lower():
        # Direct URL bounced — wrong Yardi role (Maintenance IQ vs CRM IQ).
        # Force role+DB re-selection, then retry the direct URL multiple times.
        # NOTE: Unit Vacancy is NOT in the Reports nav dropdown in any role —
        # direct URL is the only path, so UI nav fallback is not attempted.
        print(f"[rent_roll] Direct URL bounced to {page.url}. Forcing role/db re-selection.")
        _force_role_reselection(page)

        try:
            _screenshot(page, "05b_post_role_reselection")
        except Exception:
            pass

        # Yardi uses two-level auth:
        #   Level 1 — Elevate platform (handled by _force_role_reselection above)
        #   Level 2 — CRM IQ module (crmiqnet/content2/voyagerselection)
        # After Level 1 the direct URL bounces to Level 2 voyagerselection.
        # Detect and handle Level 2; if it bounces to agentdashboard, wait and retry.
        for attempt in range(1, 5):
            print(f"[rent_roll] Retrying direct navigation (attempt {attempt}/4)...")
            page.goto(report_url, wait_until="domcontentloaded")
            try:
                page.wait_for_load_state("networkidle", timeout=20000)
            except PlaywrightTimeout:
                pass
            page.wait_for_timeout(4000)

            current_url = (page.url or "").lower()
            if "unitvacancy" in current_url:
                break

            if "voyagerselection" in current_url:
                # Level 2: CRM IQ module needs its own DB/role selection.
                # Handle it directly on this page — the fixed get_by_text(exact=True)
                # selector targets the database row precisely (not a container holding all
                # rows), so page.mouse.click() at bounding_box center hits the right row.
                print(f"[rent_roll] CRM IQ voyagerselection on attempt {attempt} — "
                      f"handling Level-2 DB selection directly.")
                _handle_database_selection(page)
                page.wait_for_timeout(5000)
                continue

            # Bounced to agentdashboard or elsewhere — session still warming up
            print(f"[rent_roll] Bouncing to {page.url} (attempt {attempt}/4).")
            if attempt < 4:
                print("[rent_roll] Waiting 15s before next attempt...")
                page.wait_for_timeout(15000)
        else:
            _screenshot(page, "05c_all_retries_failed")
            raise Exception(
                f"Unit Vacancy URL unreachable after role re-selection and 4 retries. "
                f"Current URL: {page.url}. "
                f"Run 'python -m rent_roll.main --visible' to complete a fresh 2FA login."
            )

    _screenshot(page, "06_unit_vacancy_page")

    # Configure filters and click Display
    configure_report_filters(page)


def _force_role_reselection(page):
    """Re-establish the CRM IQ leasing session when the Unit Vacancy URL bounces.

    Uses the Elevate platform voyagerselection URL (content/#/app/voyagerselection)
    rather than the CRM IQ module URL (crmiqnet/content2/voyagerselection). The
    Elevate URL is the same one used during fresh 2FA login and properly initializes
    the full Voyager backend session that authorises the report URLs.

    If the Elevate URL redirects (session fully expired), falls back to re-filling
    credentials — 2FA is skipped if device is still remembered.
    """
    elevate_vs_url = config.CRM_BASE_URL + "/content/#/app/voyagerselection"
    print(f"[rent_roll] Navigating to Elevate voyagerselection for role/db re-selection.")
    page.goto(elevate_vs_url, wait_until="domcontentloaded")
    try:
        page.wait_for_load_state("networkidle", timeout=15000)
    except PlaywrightTimeout:
        pass
    page.wait_for_timeout(3000)
    _screenshot(page, "05a_elevate_voyagerselection")

    if _is_database_selection(page):
        _handle_database_selection(page)
    elif _is_2fa_page(page):
        raise Exception(
            "2FA required during role re-selection — session fully expired. "
            "Run 'python -m rent_roll.main --visible' to complete 2FA and save session."
        )
    elif _has_login_form(page):
        # Session expired: re-fill credentials. Device-remember cookie should skip 2FA.
        print("[rent_roll] Session expired — re-filling credentials.")
        page.locator(config.CRM_SELECTORS["login_username"]).first.fill(config.CRM_USERNAME)
        page.locator(config.CRM_SELECTORS["login_password"]).first.fill(config.CRM_PASSWORD)
        page.locator(config.CRM_SELECTORS["login_submit"]).first.click()
        try:
            page.wait_for_load_state("networkidle", timeout=20000)
        except PlaywrightTimeout:
            pass
        page.wait_for_timeout(2000)
        if _is_2fa_page(page):
            raise Exception(
                "2FA required after credential re-entry. "
                "Run 'python -m rent_roll.main --visible' to complete 2FA."
            )
        if _is_database_selection(page):
            _handle_database_selection(page)
    else:
        # Elevate URL redirected elsewhere (e.g., to Elevate dashboard) — fall
        # back to crmiqnet URL which shows a DB/role selection for in-session switches.
        print(f"[rent_roll] Elevate URL landed on unexpected page: {page.url} — "
              f"falling back to crmiqnet voyagerselection.")
        voyager_url = config.CRM_BASE_URL + "/crmiqnet/content2/voyagerselection"
        page.goto(voyager_url, wait_until="domcontentloaded")
        try:
            page.wait_for_load_state("networkidle", timeout=15000)
        except PlaywrightTimeout:
            pass
        page.wait_for_timeout(2000)
        if _is_database_selection(page):
            _handle_database_selection(page)
        else:
            raise RuntimeError(
                f"Could not surface role/db selection page (currently: {page.url}). "
                "Run 'python -m rent_roll.main --visible' to refresh the session manually."
            )


def _navigate_via_ui(page):
    """Navigate to Unit Vacancy via the Reports menu in the dashboard nav.
    Used when direct URL gets bounced back to the dashboard (some Yardi sessions
    block direct /reports/* URLs but allow the same destination via UI clicks)."""
    # Make sure we're on the dashboard so the nav is rendered
    page.goto(config.CRM_URL, wait_until="domcontentloaded")
    page.wait_for_load_state("networkidle")
    page.wait_for_timeout(2500)

    print("[rent_roll] Clicking Reports menu in nav...")
    reports_link = page.locator(config.CRM_SELECTORS["nav_reports_menu"]).first
    reports_link.wait_for(state="visible", timeout=10000)
    reports_link.click()
    page.wait_for_timeout(1500)
    _screenshot(page, "06a_reports_menu_open")

    print("[rent_roll] Looking for Unit Vacancy in dropdown...")
    # Dump all visible dropdown items for debugging
    try:
        items = page.evaluate("""
            () => Array.from(document.querySelectorAll(
                'ul li a, .dropdown-menu a, [role="menu"] a, [role="menuitem"], nav a'
            )).map(el => el.innerText.trim()).filter(t => t.length > 0)
        """)
        print(f"[rent_roll] Dropdown items found: {items[:30]}")
    except Exception:
        pass

    # Try to find Unit Vacancy — it may need scrolling into view
    uv_loc = page.locator(':text("Unit Vacancy")').first
    try:
        uv_loc.wait_for(state="visible", timeout=3000)
    except PlaywrightTimeout:
        # Not immediately visible — try scrolling inside the open dropdown
        print("[rent_roll] Unit Vacancy not immediately visible — trying scroll in dropdown...")
        try:
            page.evaluate("""
                () => {
                    const menu = document.querySelector(
                        'ul.dropdown-menu, [role="menu"], .dropdown-item:first-child'
                    );
                    if (menu) {
                        const parent = menu.closest('[style*="overflow"], ul, div');
                        if (parent) parent.scrollTop = 0;
                    }
                }
            """)
            page.wait_for_timeout(500)
            uv_loc.wait_for(state="visible", timeout=5000)
        except PlaywrightTimeout:
            # Still not found — hover over each top-level Reports sub-item to expose sub-menus
            print("[rent_roll] Trying to find Unit Vacancy via sub-menu hover...")
            sub_items = page.locator('ul.dropdown-menu > li, [role="menu"] > li').all()
            found = False
            for item in sub_items:
                try:
                    item.hover(timeout=1000)
                    page.wait_for_timeout(400)
                    if page.locator(':text("Unit Vacancy")').count() > 0:
                        found = True
                        break
                except Exception:
                    continue
            if not found:
                _screenshot(page, "06a2_unit_vacancy_not_found")
                raise Exception(
                    "Unit Vacancy not found in Reports dropdown after scrolling and "
                    "sub-menu hover. Check 06a2 screenshot to see current dropdown state."
                )
            uv_loc.wait_for(state="visible", timeout=5000)

    print("[rent_roll] Clicking Unit Vacancy in dropdown...")
    uv_loc.click()

    try:
        page.wait_for_load_state("networkidle", timeout=20000)
    except PlaywrightTimeout:
        pass
    page.wait_for_timeout(3000)

    if "unitvacancy" not in (page.url or "").lower():
        _screenshot(page, "06b_ui_nav_failed")
        raise Exception(
            f"UI nav to Unit Vacancy also failed; ended on {page.url}. "
            f"This likely means the current role lacks Unit Vacancy report access."
        )
    print("[rent_roll] UI navigation succeeded.")

    # Configure report filters
    configure_report_filters(page)


def configure_report_filters(page):
    """
    Unit Vacancy report filter bar fields:
    1. Property: #ycFilters-property  (Yardi autocomplete - keyboard.type triggers events, pick ng-option)
    2. Summary Type: ng-select around #ycFilters-addNewFilter-summaryType ("None" is the only option)
    3. To Date: #ycFilters-toDate  (standard text input)
    Then click Display to load the report.
    """
    from datetime import date

    today_str = date.today().strftime("%m/%d/%Y")

    # --- 1. Property autocomplete ---
    # Only count as already-set if the field is valid (no ng-invalid class).
    # Typing the property with fill() leaves the field in an invalid state even if
    # the text appears — we must check there is no validation error.
    prop_already_set = page.evaluate('''(token) => {
        const input = document.querySelector('#ycFilters-property');
        if (!input) return false;
        if (input.classList.contains('ng-invalid')) return false;
        const container = input.closest('.form-group, .yca-value') || input.parentElement;
        if (container && container.classList.contains('has-error')) return false;
        const txt = (container?.innerText || input.value || "").toLowerCase();
        return token ? txt.includes(token) : txt.length > 0;
    }''', config.PROPERTY_SEARCH_TOKEN.lower())

    if prop_already_set:
        print("[rent_roll] Property already selected.")
    else:
        print(f"[rent_roll] Setting property: {config.PROPERTY_NAME}...")

        prop_input = page.locator('#ycFilters-property')
        try:
            prop_input.wait_for(state="visible", timeout=8000)
        except PlaywrightTimeout:
            _screenshot(page, "07a_property_not_found")
            raise Exception("Property input #ycFilters-property not visible on Unit Vacancy filter page.")

        # The input has class yc-offscreen — Yardi positions the real <input> off-screen
        # and the visible, clickable element is the ancestor <div class="yca-value">.
        # Using locator.click() on the off-screen input causes Playwright to scroll it
        # into view (landing it under the fixed header nav, which then intercepts).
        # Fix: use page.mouse.click() on the yca-value container's actual bounding box.
        try:
            yca = prop_input.locator('xpath=ancestor::div[contains(@class,"yca-value")]').first
            box = yca.bounding_box(timeout=4000)
            if not box:
                raise Exception("bounding_box() returned None")
            cx = box["x"] + box["width"] / 2
            cy = box["y"] + box["height"] / 2
            page.mouse.click(cx, cy)
            print(f"[rent_roll] Clicked property yca-value container at ({cx:.0f}, {cy:.0f}).")
        except Exception as e_click:
            print(f"[rent_roll] yca-value click failed ({e_click!r:.80}) — JS fallback.")
            page.evaluate("""() => {
                const el = document.querySelector('#ycFilters-property');
                if (!el) return;
                const container = el.closest('.yca-value') || el.parentElement;
                if (container) container.dispatchEvent(new MouseEvent('click', {bubbles:true, cancelable:true}));
                el.focus();
            }""")
        page.wait_for_timeout(300)
        page.keyboard.press("Control+a")
        page.keyboard.press("Backspace")
        page.wait_for_timeout(200)
        page.keyboard.type(config.PROPERTY_NAME, delay=50)

        # Wait up to 10s for the ng-select autocomplete dropdown to appear.
        # Yardi's server-side lookup can take >2.5s on a cold session.
        try:
            page.wait_for_function(
                "() => document.querySelectorAll('.ng-option, .ng-dropdown-panel .ng-option').length > 0",
                timeout=10000,
            )
        except Exception:
            pass  # will screenshot and try selectors below regardless

        _screenshot(page, "07a_property_autocomplete")

        # Click the first visible ng-option using a CDP-trusted mouse event.
        # locator.click() fires an untrusted event that Yardi's Angular component
        # may ignore; page.mouse.click() at the bounding-box center is trusted.
        clicked = False
        for sel in [
            f'.ng-option:has-text("{config.PROPERTY_SEARCH_TOKEN}")',
            '.ng-dropdown-panel .ng-option',
            '.ng-dropdown-panel-items .ng-option',
            'ng-dropdown-panel .ng-option',
            f'[role="option"]:has-text("{config.PROPERTY_SEARCH_TOKEN}")',
        ]:
            try:
                sug = page.locator(sel).first
                sug.wait_for(state="visible", timeout=2000)
                box = sug.bounding_box(timeout=2000)
                if box:
                    page.mouse.click(box["x"] + box["width"] / 2, box["y"] + box["height"] / 2)
                else:
                    sug.click()
                clicked = True
                print(f"[rent_roll] Property suggestion clicked via: {sel}")
                break
            except (PlaywrightTimeout, Exception):
                continue

        if not clicked:
            dom_info = page.evaluate("""() => {
                const els = Array.from(document.querySelectorAll(
                    'ul, ol, [role="listbox"], [class*="dropdown"], [class*="autocomplete"], ng-dropdown-panel'
                )).filter(el => { const r = el.getBoundingClientRect(); return r.height > 5 && r.width > 5; });
                return els.slice(0, 5).map(el => el.className + ': ' + el.innerText.slice(0, 120)).join(' | ');
            }""")
            print(f"[rent_roll] Property dropdown DOM: {dom_info}")
            page.keyboard.press("Enter")
            print("[rent_roll] Property: no suggestion matched — pressed Enter as fallback.")

        page.wait_for_timeout(800)

        # Confirm the autocomplete dropdown is actually dismissed. If it's still
        # visible after clicking the option, Angular didn't register the selection —
        # press Escape to close it (which also aborts the input, leaving the field
        # in the pre-typed state), then press Enter as a last resort.
        try:
            still_open = page.locator('.ng-dropdown-panel').first.is_visible()
            if still_open:
                print("[rent_roll] Autocomplete still open after click — pressing Escape then Enter.")
                page.keyboard.press("Escape")
                page.wait_for_timeout(200)
                page.keyboard.press("Enter")
                page.wait_for_timeout(500)
        except Exception:
            pass

    _screenshot(page, "07b_property_done")

    # --- 2. Summary Type (ng-select, "None" is the only valid option) ---
    summary_already_set = page.evaluate('''() => {
        const ngSelect = document.querySelector('ng-select[aria-labelledby*="summaryType"]') ||
                          document.querySelector('#ycFilters-addNewFilter-summaryType')?.closest('ng-select');
        if (!ngSelect) return false;
        const txt = (ngSelect.innerText || "").trim();
        if (!txt) return false;
        if (/^-*\\s*select/i.test(txt)) return false;
        return true;
    }''')

    if summary_already_set:
        print("[rent_roll] Summary Type already selected.")
    else:
        print("[rent_roll] Selecting Summary Type (None)...")
        summary_container = page.locator('#ycFilters-addNewFilter-summaryType').locator('xpath=ancestor::ng-select')
        try:
            summary_container.first.click()
        except Exception:
            page.mouse.click(488, 92)
        page.wait_for_timeout(1000)
        _screenshot(page, "07c_summary_dropdown_open")

        try:
            option = page.locator('.ng-dropdown-panel .ng-option, .ng-dropdown-panel-items .ng-option, ng-dropdown-panel .ng-option').first
            option.wait_for(state="visible", timeout=5000)
            option.click()
            print("[rent_roll] Summary Type selected.")
        except PlaywrightTimeout:
            page.keyboard.press("Enter")
            print("[rent_roll] Summary Type: pressed Enter.")
        page.wait_for_timeout(500)

    _screenshot(page, "07d_summary_done")

    # --- 3. To Date ---
    date_input = page.locator('#ycFilters-toDate')
    try:
        date_input.wait_for(state="visible", timeout=5000)
        current_val = date_input.input_value()
        if current_val == today_str:
            print(f"[rent_roll] To Date already set: {today_str}")
        else:
            date_input.click(click_count=3)
            date_input.fill(today_str)
            page.mouse.click(10, 200)
            page.wait_for_timeout(500)
            print(f"[rent_roll] Set To Date: {today_str}")
    except PlaywrightTimeout:
        print("[rent_roll] Date field not found.")

    _screenshot(page, "08_filters_ready")

    # --- 4. Click Display ---
    # NOTE: wait_for_load_state is intentionally in a SEPARATE try/except from the
    # button find/click — a networkidle timeout (Angular still busy) must not be
    # misreported as "Display button not found."
    print("[rent_roll] Clicking Display button...")
    display_clicked = False

    for sel in [
        'button:has-text("Display")',
        'a:has-text("Display")',
        '[class*="btn"]:has-text("Display")',
    ]:
        try:
            btn = page.locator(sel).first
            btn.wait_for(state="visible", timeout=3000)
            btn.click()
            display_clicked = True
            print(f"[rent_roll] Display clicked via: {sel}")
            break
        except (PlaywrightTimeout, Exception):
            continue

    if not display_clicked:
        # JS fallback: find any button/link whose text starts with "Display"
        result = page.evaluate("""() => {
            const all = Array.from(document.querySelectorAll('button, a, [role="button"]'));
            const btn = all.find(el => {
                const t = el.textContent.trim();
                return t === 'Display' || (t.startsWith('Display') && t.length < 15);
            });
            if (!btn) {
                return 'not found | buttons: ' + all.slice(0, 12)
                    .map(el => el.tagName + ':' + el.textContent.trim().slice(0, 25)).join(', ');
            }
            btn.click();
            btn.dispatchEvent(new MouseEvent('click', {bubbles: true, cancelable: true}));
            return 'clicked: ' + btn.tagName + ' class=' + (btn.className || '').slice(0, 60);
        }""")
        print(f"[rent_roll] Display JS click: {result}")
        display_clicked = result.startswith('clicked:')

    if display_clicked:
        try:
            page.wait_for_load_state("networkidle", timeout=30000)
        except PlaywrightTimeout:
            pass
        page.wait_for_timeout(5000)
        print("[rent_roll] Report displayed.")
    else:
        print("[rent_roll] ERROR: Could not find Display button.")

    _screenshot(page, "09_report_displayed")


def export_report(page) -> Path:
    """
    Export the Unit Vacancy report as Excel.
    The Display button is a split button - the dropdown caret reveals export options.
    """
    _screenshot(page, "10_before_export")

    # The "Display" button has a dropdown caret (split button).
    # Click the dropdown toggle (the small arrow part) to reveal export options.
    # Common patterns for split button dropdowns:
    dropdown_selectors = [
        # Bootstrap split button pattern: the caret/toggle next to Display
        'button.dropdown-toggle:near(:text("Display"))',
        'button:has-text("Display") + button.dropdown-toggle',
        '.btn-group:has(:text("Display")) .dropdown-toggle',
        # The dropdown arrow itself
        'button:has-text("Display") >> xpath=following-sibling::button',
        # Or maybe the Display button itself is the dropdown trigger
        'button:has-text("Display")[data-bs-toggle="dropdown"]',
        'button:has-text("Display")[data-toggle="dropdown"]',
    ]

    dropdown_opened = False
    for selector in dropdown_selectors:
        try:
            toggle = page.locator(selector).first
            toggle.wait_for(state="visible", timeout=3000)
            toggle.click()
            page.wait_for_timeout(500)
            _screenshot(page, "10_dropdown_opened")
            dropdown_opened = True
            break
        except (PlaywrightTimeout, Exception):
            continue

    if not dropdown_opened:
        # Fallback: try clicking the Display button's parent area looking for the caret
        # The Display button might have a dropdown arrow as part of the same element
        try:
            display_area = page.locator('button:has-text("Display")').first
            # Get the bounding box and click the right edge (where the caret likely is)
            box = display_area.bounding_box()
            if box:
                page.mouse.click(box["x"] + box["width"] - 10, box["y"] + box["height"] / 2)
                page.wait_for_timeout(500)
                _screenshot(page, "10_dropdown_via_caret_click")
                dropdown_opened = True
        except Exception:
            pass

    if not dropdown_opened:
        _screenshot(page, "10_no_dropdown")
        raise Exception(
            "Could not open the Display button dropdown for export. "
            "Check screenshots/10_*.png"
        )

    # Now look for Excel/PDF export options in the dropdown
    excel_selectors = [
        'a:has-text("Excel")',
        'button:has-text("Excel")',
        'a:has-text("Export to Excel")',
        'a:has-text("XLS")',
        '.dropdown-item:has-text("Excel")',
        '.dropdown-menu a:has-text("Excel")',
        'li:has-text("Excel") a',
    ]

    with page.expect_download(timeout=config.EXPORT_TIMEOUT) as download_info:
        export_clicked = False
        for selector in excel_selectors:
            try:
                excel_opt = page.locator(selector).first
                excel_opt.wait_for(state="visible", timeout=3000)
                excel_opt.click()
                export_clicked = True
                break
            except (PlaywrightTimeout, Exception):
                continue

        if not export_clicked:
            _screenshot(page, "10_no_excel_option")
            raise Exception(
                "Excel option not found in dropdown. "
                "Check screenshots/10_dropdown_opened_*.png and 10_no_excel_option_*.png"
            )

    download = download_info.value
    file_name = download.suggested_filename or f"unit_vacancy_{int(time.time())}.xlsx"
    save_path = config.DOWNLOAD_DIR / file_name
    download.save_as(save_path)

    return save_path


# ---------------------------------------------------------------------------
# Helper functions
# ---------------------------------------------------------------------------

def _is_dashboard(page) -> bool:
    """Check if we're on the CRM IQ *leasing* dashboard (not Maintenance IQ or Elevate).

    Maintenance IQ also has dashboard-like elements ('Priority', '[class*=dashboard]')
    so we only match on identifiers that are exclusive to the CRM IQ leasing role.
    """
    # URL is the most reliable signal — agentdashboard only appears in the leasing role
    try:
        if "agentdashboard" in (page.url or "").lower():
            return True
    except Exception:
        pass
    for selector in (
        'text="Daily Completion Score"',
        'text="Agent Dashboard"',
        '[class*="agent-dashboard"]',
    ):
        try:
            page.locator(selector).first.wait_for(state="visible", timeout=2000)
            return True
        except Exception:
            # Catch PlaywrightTimeout AND mid-navigation "browser closed" errors
            continue
    return False


def _is_2fa_page(page) -> bool:
    """Check if we're on the 2FA verification code page."""
    try:
        page.locator('text="Verification Code"').first.wait_for(state="visible", timeout=3000)
        return True
    except PlaywrightTimeout:
        pass
    try:
        page.locator('text="Enter the code sent to your phone"').first.wait_for(state="visible", timeout=2000)
        return True
    except PlaywrightTimeout:
        return False


def _is_database_selection(page) -> bool:
    """Yardi occasionally interrupts with a 'Database Selection' / voyagerselection
    page (typically after a session timeout). We handle by clicking the configured
    database (config.CRM_DB_NAME)."""
    try:
        if "voyagerselection" in (page.url or "").lower():
            return True
    except Exception:
        pass
    try:
        page.locator(':text("Database Selection")').first.wait_for(state="visible", timeout=1500)
        return True
    except PlaywrightTimeout:
        return False


def _handle_database_selection(page):
    """Walk the full Role + Database selection flow.

    Yardi shows a Database Selection page after session expiry. Just clicking
    the database lets Yardi default to whatever role it wants — which historically
    lands us in a Maintenance IQ role that has no access to
    /reports/unitvacancy or /reports/boxscoresummary. We have to explicitly
    click 'Change Role' first and pick the CRM IQ leasing role so it gets
    bound to the new session.
    """
    print("[rent_roll] Database Selection page detected - starting Role + DB selection flow.")

    # Zoom out to 50% so the full role list fits in the viewport.
    # On Windows Server the browser may open at 100-150% zoom, which pushes
    # the CRM IQ leasing role (bottom of the list) below the
    # visible area. Ctrl+- five times: 100→90→80→75→67→50 %.
    try:
        for _ in range(5):
            page.keyboard.press("Control+-")
            page.wait_for_timeout(80)
        print("[rent_roll] Zoomed browser out to ~50% to reveal full role list.")
    except Exception:
        pass

    _screenshot(page, "01b_database_selection")

    # Step 1: click "Change Role" to get to the Role list
    try:
        change_role = page.locator(
            'a:has-text("Change Role"), button:has-text("Change Role"), :text("Change Role")'
        ).first
        if change_role.is_visible(timeout=3000):
            change_role.click()
            try:
                page.wait_for_load_state("networkidle", timeout=10000)
            except PlaywrightTimeout:
                pass
            page.wait_for_timeout(1500)
            _screenshot(page, "01b2_role_list")
            print("[rent_roll] Clicked 'Change Role'.")
        else:
            print("[rent_roll] 'Change Role' link not visible — skipping role pick.")
    except PlaywrightTimeout:
        print("[rent_roll] 'Change Role' link not found — skipping role pick.")

    # Step 2: pick the leasing role.
    # The ONLY correct role is the CRM IQ leasing role (config.CRM_ROLE_NAME, per
    # updated login steps). At 100% browser zoom this role appears at the BOTTOM of
    # the list and may scroll off screen — scroll_into_view_if_needed() brings it into
    # view before checking visibility so is_visible() returns True.
    role_candidates = (config.CRM_ROLE_NAME,)
    picked = False
    for label in role_candidates:
        try:
            role_link = page.locator(f':text-is("{label}")').first
            if not role_link.count():
                role_link = page.locator(f':text("{label}")').first
                if not role_link.count():
                    print(f"[rent_roll] Role {label!r} not found in DOM.")
                    continue
            # Scroll into view in case the zoomed modal pushes it below the viewport
            try:
                role_link.scroll_into_view_if_needed(timeout=3000)
                page.wait_for_timeout(300)
            except Exception:
                pass
            if not role_link.is_visible(timeout=2000):
                print(f"[rent_roll] Role {label!r} still not visible after scroll.")
                continue
            actual_text = (role_link.text_content() or "")
            if "maintenance" in actual_text.lower():
                print(f"[rent_roll] Skipping maintenance role: {actual_text!r}")
                continue
            role_link.click()
            print(f"[rent_roll] Selected role {label!r}.")
            try:
                page.wait_for_load_state("networkidle", timeout=10000)
            except PlaywrightTimeout:
                pass
            page.wait_for_timeout(1500)
            _screenshot(page, "01b3_role_picked")
            picked = True
            break
        except PlaywrightTimeout:
            continue
    if not picked:
        print(f"[rent_roll] Role {config.CRM_ROLE_NAME!r} not found — "
              f"role list may not have loaded. Check 01b2_role_list screenshot.")

    # Step 3: pick the configured database (config.CRM_DB_NAME).
    # The modal is an ngb-modal-window. Its modal-header div intercepts pointer
    # events at the list/search coordinates, so normal clicks fail.
    # Fix: force=True bypasses Playwright's "subtree intercepts pointer events"
    # check and still dispatches real mouse events that trigger Angular's (click).
    # Click ONCE, then wait up to 20s — never retry mid-navigation.
    page.wait_for_timeout(2000)
    if _is_database_selection(page):
        db_clicked = False

        # Use page.mouse.click() at the element's bounding-box center.
        # This dispatches a CDP-injected TRUSTED mouse event (isTrusted=true),
        # unlike locator.click(force=True) which calls HTMLElement.click() and
        # produces an untrusted event that Angular components may ignore.
        #
        # IMPORTANT: use get_by_text(exact=True) rather than li:has-text().
        # :has-text() matches ANCESTOR elements whose subtree contains the text,
        # so it can match a parent <li> that wraps ALL three database rows.
        # Clicking that container's bounding-box CENTER lands on TEST (middle row).
        # get_by_text(exact=True) targets the innermost element whose trimmed
        # textContent IS exactly the database name, giving the correct box.
        try:
            db_row = page.get_by_text(config.CRM_DB_NAME, exact=True).first
            box = db_row.bounding_box(timeout=5000)
            if not box:
                raise Exception("bounding_box() returned None")
            cx = box["x"] + box["width"] / 2
            cy = box["y"] + box["height"] / 2
            page.mouse.click(cx, cy)
            print(f"[rent_roll] Mouse-clicked {config.CRM_DB_NAME!r} at ({cx:.0f}, {cy:.0f}).")
            db_clicked = True
        except Exception as e:
            print(f"[rent_roll] Mouse click failed ({e!r:.120}) — JS dispatch fallback.")
            page.evaluate("""(dbName) => {
                const walker = document.createTreeWalker(document.body, NodeFilter.SHOW_TEXT);
                let node;
                while ((node = walker.nextNode())) {
                    if (node.nodeValue && node.nodeValue.trim() === dbName) {
                        let el = node.parentElement;
                        for (let i = 0; i < 8; i++) {
                            if (!el || el === document.body) break;
                            el.dispatchEvent(new MouseEvent('click', {bubbles:true, cancelable:true, composed:true}));
                            el = el.parentElement;
                        }
                        return;
                    }
                }
            }""", config.CRM_DB_NAME)
            print("[rent_roll] Dispatched click chain via JS tree walker.")

        # After clicking the database, Angular performs an async navigation.
        # Do NOT navigate away — that interrupts the routing and prevents the
        # Voyager backend session from initialising.
        # Wait for the URL to change away from voyagerselection (up to 30s),
        # then a short additional warm-up for the backend to be ready.
        try:
            page.wait_for_url(
                lambda url: url is not None and "voyagerselection" not in url.lower(),
                timeout=30000,
            )
            print("[rent_roll] Angular navigated away from voyagerselection.")
        except PlaywrightTimeout:
            print("[rent_roll] Still on voyagerselection after 30s — continuing.")

        if db_clicked:
            print(f"[rent_roll] Selected database {config.CRM_DB_NAME!r}.")

    print("[rent_roll] Waiting for Yardi session warm-up after role/db selection...")
    try:
        page.wait_for_timeout(10000)
    except Exception:
        pass
    try:
        _screenshot(page, "01c_post_database_selection")
    except Exception:
        pass


def _has_login_form(page) -> bool:
    """Check if the current page has a login form."""
    try:
        page.locator('input[type="password"]').first.wait_for(state="visible", timeout=3000)
        return True
    except PlaywrightTimeout:
        return False


def _wait_for_dashboard_after_2fa(page, timeout: int = 300000):
    """Wait for the dashboard to appear after user completes 2FA.

    After 2FA, Yardi redirects to the Elevate DB Selection (role + DB picker)
    before loading the CRM IQ dashboard. Detect and handle it automatically —
    the user only needs to enter the 2FA code; role/DB selection is scripted.
    """
    start = time.time()
    db_handled = False
    while (time.time() - start) * 1000 < timeout:
        try:
            if _is_dashboard(page):
                return
            # After 2FA the Elevate platform shows DB Selection before the dashboard.
            # Handle it once — the flag prevents re-entering on transient page states.
            if not db_handled and _is_database_selection(page):
                print("[rent_roll] Elevate DB Selection appeared after 2FA — "
                      "handling role/DB selection automatically.")
                _handle_database_selection(page)
                db_handled = True
                page.wait_for_timeout(5000)
                continue
        except Exception:
            # Page may be mid-navigation (yauthpostback2 redirect chain) —
            # "Target page... has been closed" is transient here, not fatal.
            pass
        try:
            page.wait_for_timeout(2000)
        except Exception:
            pass
    raise Exception(
        "Timed out waiting for dashboard after 2FA. "
        "Did you enter the verification code and click SUBMIT?"
    )


def _wait_for_dashboard(page):
    """Wait for the CRM dashboard to finish loading after login."""
    try:
        spinner = page.locator(config.CRM_SELECTORS["loading_spinner"]).first
        spinner.wait_for(state="hidden", timeout=config.LOGIN_TIMEOUT)
    except PlaywrightTimeout:
        pass
    page.wait_for_load_state("networkidle")


def _wait_for_report_loaded(page):
    """Wait for the rent roll report table/content to appear."""
    try:
        table = page.locator(config.CRM_SELECTORS["report_table"]).first
        table.wait_for(state="visible", timeout=config.PAGE_LOAD_TIMEOUT)
    except PlaywrightTimeout:
        pass


def _screenshot(page, name: str):
    """Save a debug screenshot with timestamp."""
    config.SCREENSHOT_DIR.mkdir(parents=True, exist_ok=True)
    timestamp = int(time.time())
    path = config.SCREENSHOT_DIR / f"{name}_{timestamp}.png"
    try:
        page.screenshot(path=str(path), full_page=True)
    except Exception:
        pass
