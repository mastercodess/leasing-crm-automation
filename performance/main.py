"""
Weekly Team Performance Report - Main Orchestrator

Usage:
    python -m performance.main                        # Full run (previous week, headless)
    python -m performance.main --visible              # Show browser
    python -m performance.main --dry-run              # Scrape + print, don't upload
    python -m performance.main --week-of 2026-04-28   # Specific week (any date in that week)
"""

import argparse
import sys
from datetime import date, datetime

from playwright.sync_api import sync_playwright, TimeoutError as PlaywrightTimeout

from rent_roll import config as base_config
from rent_roll.crm_export import login, BROWSER_STATE_DIR
from . import config as perf_config
from .scraper import scrape_agent_performance
from .builder import build_report, format_preview
from .sheets_writer import write_report


def main():
    parser = argparse.ArgumentParser(description="Weekly Team Performance Report")
    parser.add_argument("--visible", action="store_true", help="Show browser window")
    parser.add_argument("--dry-run", action="store_true", help="Scrape only, don't upload")
    parser.add_argument("--week-of", type=str, help="Any date in target week (YYYY-MM-DD). Default: previous week")
    args = parser.parse_args()

    # Determine week
    if args.week_of:
        try:
            ref_date = date.fromisoformat(args.week_of)
        except ValueError:
            print(f"[ERROR] Invalid date: {args.week_of}. Use YYYY-MM-DD.")
            sys.exit(1)
        from dar.config import get_week_monday, get_week_sunday
        monday = get_week_monday(ref_date)
        sunday = get_week_sunday(monday)
    else:
        monday, sunday = perf_config.get_previous_week()

    print(f"{'='*60}")
    print(f"  WEEKLY TEAM PERFORMANCE REPORT")
    print(f"  {datetime.now().strftime('%A, %B %d, %Y at %I:%M %p')}")
    print(f"  Week: {monday.strftime('%m/%d/%Y')} - {sunday.strftime('%m/%d/%Y')}")
    print(f"{'='*60}\n")

    # Validate
    if not base_config.CRM_USERNAME or not base_config.CRM_PASSWORD:
        print("[ERROR] CRM credentials not set in .env file.")
        sys.exit(1)
    if not args.dry_run and not base_config.GOOGLE_CREDENTIALS_PATH.exists():
        print(f"[ERROR] Google credentials not found.")
        sys.exit(1)

    # Launch browser and scrape
    headless = not args.visible
    base_config.SCREENSHOT_DIR.mkdir(parents=True, exist_ok=True)
    BROWSER_STATE_DIR.mkdir(parents=True, exist_ok=True)

    with sync_playwright() as p:
        browser = p.chromium.launch_persistent_context(
            user_data_dir=str(BROWSER_STATE_DIR),
            headless=headless,
            viewport={"width": 2560, "height": 1440},
            device_scale_factor=1,
        )
        page = browser.pages[0] if browser.pages else browser.new_page()
        page.set_default_timeout(base_config.PAGE_LOAD_TIMEOUT)

        try:
            print("[perf] Logging into CRM IQ...")
            login(page, headless=headless)
            print("[perf] Login successful.\n")

            agent_data = scrape_agent_performance(page, monday, sunday)

        except PlaywrightTimeout as e:
            print(f"[perf] ERROR: Timeout - {e}")
            sys.exit(1)
        except Exception as e:
            print(f"[perf] ERROR: {e}")
            sys.exit(1)
        finally:
            browser.close()

    # Build report
    print("\n[perf] Building report...")
    report_rows = build_report(agent_data, monday, sunday)

    if args.dry_run:
        print(format_preview(report_rows))
        print("\n[DRY RUN] No data uploaded.")
    else:
        success = write_report(monday, sunday, agent_data)
        if success:
            print(f"\n[SUCCESS] Performance report written.")
        else:
            print(f"\n[FAILED] Upload failed.")
            sys.exit(1)

    print(f"\n{'='*60}")
    print(f"  DONE")
    print(f"{'='*60}")


if __name__ == "__main__":
    main()
