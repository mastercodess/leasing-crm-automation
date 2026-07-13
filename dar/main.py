"""
DAR (Daily Activity Report) - Main Orchestrator

Usage:
    python -m dar.main                        # Full run (headless)
    python -m dar.main --visible              # Show browser (debugging/2FA)
    python -m dar.main --dry-run              # Scrape + print, don't upload
    python -m dar.main --visible --dry-run    # Watch scraping, print results
    python -m dar.main --week-of 2026-04-28   # Override week (Monday date)
"""

import argparse
import sys
from datetime import date, datetime

from playwright.sync_api import sync_playwright, TimeoutError as PlaywrightTimeout

from rent_roll import config as base_config
from rent_roll.crm_export import login

# DAR uses its OWN browser state directory so it never corrupts the rent roll's
# CRM IQ leasing session by switching to Maintenance IQ.
DAR_BROWSER_STATE_DIR = base_config.PROJECT_ROOT / ".browser_state_dar"
from . import config as dar_config
from .crm_scraper import scrape_box_score_daily, scrape_lead_stage
from .dar_builder import build_dar, format_dar_preview
from .sheets_writer import write_dar_tab


def main():
    parser = argparse.ArgumentParser(description="EOD Daily Activity Report")
    parser.add_argument("--visible", action="store_true", help="Show browser window")
    parser.add_argument("--dry-run", action="store_true", help="Scrape only, print results, don't upload")
    parser.add_argument("--week-of", type=str, help="Monday of target week (YYYY-MM-DD), default: current week")
    args = parser.parse_args()

    # Determine week
    if args.week_of:
        try:
            ref_date = date.fromisoformat(args.week_of)
        except ValueError:
            print(f"[ERROR] Invalid date format: {args.week_of}. Use YYYY-MM-DD.")
            sys.exit(1)
        week_start = dar_config.get_week_monday(ref_date)
    else:
        week_start = dar_config.get_week_monday()

    week_end = dar_config.get_week_sunday(week_start)
    # to_date is the earlier of week_end or today
    today = date.today()
    to_date = min(week_end, today)

    print(f"{'='*60}")
    print(f"  DAILY ACTIVITY REPORT (DAR)")
    print(f"  {datetime.now().strftime('%A, %B %d, %Y at %I:%M %p')}")
    print(f"  Week: {week_start.strftime('%m/%d/%Y')} - {week_end.strftime('%m/%d/%Y')}")
    print(f"  Pulling data through: {to_date.strftime('%m/%d/%Y')}")
    print(f"{'='*60}\n")

    # Validate config
    if not base_config.CRM_USERNAME or not base_config.CRM_PASSWORD:
        print("[ERROR] CRM credentials not set in .env file.")
        sys.exit(1)

    if not args.dry_run:
        if not base_config.GOOGLE_SHEET_ID:
            print("[ERROR] GOOGLE_SHEET_ID not set in .env file.")
            sys.exit(1)
        if not base_config.GOOGLE_CREDENTIALS_PATH.exists():
            print(f"[ERROR] Google credentials not found at: {base_config.GOOGLE_CREDENTIALS_PATH}")
            sys.exit(1)

    # Launch browser and scrape
    headless = not args.visible
    base_config.SCREENSHOT_DIR.mkdir(parents=True, exist_ok=True)
    DAR_BROWSER_STATE_DIR.mkdir(parents=True, exist_ok=True)

    with sync_playwright() as p:
        browser = p.chromium.launch_persistent_context(
            user_data_dir=str(DAR_BROWSER_STATE_DIR),
            headless=headless,
            viewport={"width": 2560, "height": 1440},
            device_scale_factor=1,
        )
        page = browser.pages[0] if browser.pages else browser.new_page()
        page.set_default_timeout(base_config.PAGE_LOAD_TIMEOUT)

        try:
            # Step 1: Login
            print("[dar] Logging into CRM IQ...")
            login(page, headless=headless)
            print("[dar] Login successful.\n")

            # Step 2: Scrape Box Score (full week + drill-down for daily)
            print("[dar] --- Box Score Summary ---")
            daily_box_scores = scrape_box_score_daily(page, browser, week_start, to_date)
            print()

            # Step 3: Scrape Lead Stage (needs browser context for drill-down tabs)
            print("[dar] --- Lead Stage Summary ---")
            lead_stage = scrape_lead_stage(page, browser, week_start, to_date)
            print()

        except PlaywrightTimeout as e:
            print(f"[dar] ERROR: Timeout - {e}")
            print(f"[dar] Check screenshots/ for details.")
            sys.exit(1)
        except Exception as e:
            print(f"[dar] ERROR: {e}")
            print(f"[dar] Check screenshots/ for details.")
            sys.exit(1)
        finally:
            browser.close()

    # Step 4: Build DAR
    print("[dar] Building DAR...")
    dar_data = build_dar(daily_box_scores, lead_stage, week_start, week_end)

    if args.dry_run:
        print(format_dar_preview(dar_data))
        print(f"\n[DRY RUN] No data uploaded to Sheets.")
    else:
        # Step 5: Write to Sheets
        success = write_dar_tab(week_start, dar_data)
        if success:
            tab_name = dar_config.week_tab_name(week_start)
            print(f"\n[SUCCESS] DAR written to tab '{tab_name}'.")
        else:
            print(f"\n[FAILED] DAR upload failed.")
            sys.exit(1)

    print(f"\n{'='*60}")
    print(f"  DONE")
    print(f"{'='*60}")


if __name__ == "__main__":
    main()
