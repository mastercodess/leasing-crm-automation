"""
Orchestrator for the applicant tracker scraper.

Usage:
    python -m applicants.main
    python -m applicants.main --visible
    python -m applicants.main --dry-run
"""
from __future__ import annotations

import sys
from datetime import datetime

from . import config
from .scraper import scrape_all
from .sheets_writer import upsert_applications, upsert_moveins


def to_application_row(scraped: dict) -> dict:
    """Map scraped row -> applications column dict (Pipeline A)."""
    return {
        "CRM Guest Card ID": scraped["guest_card_id"],
        "Applicant Name": scraped["applicant_name"],
        "Unit Number": scraped["unit_number"],
        "Application Date": scraped.get("app_started", ""),
        "Current Stage": scraped["bucket"],  # "Application in Progress" or "Non-Approved Applicants"
        "CRM Status": scraped.get("next_step", ""),
    }


def to_movein_row(scraped: dict) -> dict:
    """Map scraped row -> move-ins column dict (Pipeline B)."""
    return {
        "CRM Guest Card ID": scraped["guest_card_id"],
        "Resident Name": scraped["applicant_name"],
        "Unit Number": scraped["unit_number"],
        "Move-In Date": scraped.get("move_in_date", ""),
        "Move-In Stage": scraped["bucket"],
        "Lease Status": config.BUCKET_TO_LEASE_STATUS.get(scraped["bucket"], ""),
    }


def main(argv: list[str]) -> int:
    visible = "--visible" in argv
    dry_run = "--dry-run" in argv

    started = datetime.now()
    print("=" * 60)
    print(f"  APPLICANT TRACKER SCRAPER")
    print(f"  {started.strftime('%A, %B %d, %Y at %I:%M %p')}")
    print("=" * 60)

    rows = scrape_all(headless=not visible)
    print(f"\n[summary] Total rows scraped: {len(rows)}")

    apps = [to_application_row(r) for r in rows if r["bucket"] in config.APPLICANT_BUCKETS]
    moveins = [to_movein_row(r) for r in rows if r["bucket"] in config.MOVEIN_BUCKETS]
    print(f"[summary] Pipeline A (applications): {len(apps)}")
    print(f"[summary] Pipeline B (move-ins):     {len(moveins)}")

    if dry_run:
        print("\n[dry-run] Sample application rows:")
        for r in apps[:3]:
            print(f"  {r}")
        print("[dry-run] Sample move-in rows:")
        for r in moveins[:3]:
            print(f"  {r}")
        print("[dry-run] No writes performed.")
        return 0

    if apps:
        result = upsert_applications(apps)
        print(f"[sheet] applications upsert: {result}")
    if moveins:
        result = upsert_moveins(moveins)
        print(f"[sheet] move-ins upsert:     {result}")

    print("\n" + "=" * 60)
    print("  DONE")
    print("=" * 60)
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
