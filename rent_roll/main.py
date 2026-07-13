"""
Rent Roll Daily Update - Main Orchestrator

Usage:
    python -m rent_roll.main                  # Full run (headless)
    python -m rent_roll.main --visible        # Run with visible browser (debugging)
    python -m rent_roll.main --dry-run        # Export only, print data, don't upload
    python -m rent_roll.main --upload-only FILE  # Skip CRM, upload existing file
"""

import argparse
import sys
from datetime import datetime
from pathlib import Path

from . import config
from .crm_export import run_export
from .sheets_writer import upload_rent_roll, parse_export


def main():
    parser = argparse.ArgumentParser(description="Daily Rent Roll Update")
    parser.add_argument("--visible", action="store_true", help="Show browser window (for debugging)")
    parser.add_argument("--dry-run", action="store_true", help="Export and parse only, don't upload to Sheets")
    parser.add_argument("--upload-only", type=str, help="Skip CRM export, upload an existing file")
    args = parser.parse_args()

    print(f"{'='*60}")
    print(f"  RENT ROLL DAILY UPDATE")
    print(f"  {datetime.now().strftime('%A, %B %d, %Y at %I:%M %p')}")
    print(f"{'='*60}\n")

    # Validate config
    if not args.upload_only:
        if not config.CRM_USERNAME or not config.CRM_PASSWORD:
            print("[ERROR] CRM credentials not set in .env file.")
            print("        Please set CRM_USERNAME and CRM_PASSWORD.")
            sys.exit(1)

    if not args.dry_run:
        if not config.GOOGLE_SHEET_ID:
            print("[ERROR] GOOGLE_SHEET_ID not set in .env file.")
            sys.exit(1)
        if not config.GOOGLE_CREDENTIALS_PATH.exists():
            print(f"[ERROR] Google credentials not found at: {config.GOOGLE_CREDENTIALS_PATH}")
            print("        Please add your service account JSON key file.")
            sys.exit(1)

    # Step 1: Get the export file
    if args.upload_only:
        file_path = Path(args.upload_only)
        if not file_path.exists():
            print(f"[ERROR] File not found: {file_path}")
            sys.exit(1)
        print(f"[rent_roll] Using existing file: {file_path}\n")
    else:
        headless = not args.visible
        file_path = run_export(headless=headless)
        if file_path is None:
            print("\n[FAILED] CRM export failed. Check screenshots/ for details.")
            sys.exit(1)
        print()

    # Step 2: Parse and optionally upload
    if args.dry_run:
        df = parse_export(file_path)
        print(f"\n--- DRY RUN: Preview of data ---")
        print(f"Columns: {list(df.columns)}")
        print(f"Rows: {len(df)}")
        print(f"\nFirst 10 rows:")
        print(df.head(10).to_string())
        print(f"\n[DRY RUN] No data uploaded to Sheets.")
    else:
        success = upload_rent_roll(file_path)
        if success:
            print(f"\n[SUCCESS] Rent roll updated in Google Sheets.")
            # Cleanup downloaded file
            if not args.upload_only:
                file_path.unlink(missing_ok=True)
                print(f"[cleanup] Removed temporary export file.")
        else:
            print(f"\n[FAILED] Upload to Google Sheets failed.")
            sys.exit(1)

    print(f"\n{'='*60}")
    print(f"  DONE")
    print(f"{'='*60}")


if __name__ == "__main__":
    main()
