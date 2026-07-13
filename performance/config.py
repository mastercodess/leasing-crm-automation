"""Performance report configuration."""

import os
from datetime import date, timedelta
from pathlib import Path

from dotenv import load_dotenv

load_dotenv(Path(__file__).parent.parent / ".env")

# Weekly performance workbook (separate from the rent roll sheet).
GOOGLE_SHEET_ID = os.getenv("PERFORMANCE_SHEET_ID", "")

# Leasing agents whose CRM names we match in the Lead Stage table. Comma-separated
# in .env (TEAM_AGENTS); real names live there (git-ignored), see .env.example.
AGENTS = [a.strip() for a in os.getenv("TEAM_AGENTS", "").split(",") if a.strip()]

# Lead Stage columns we need (in CRM table order)
CRM_COLUMNS = ["Unique Leads", "Appointments", "First Shows", "Applications", "Approvals"]

# Output column mapping
OUTPUT_COLUMNS = [
    "Team Member:",
    "Leads",
    "Appointments Set",
    "Lead to Appointment ratio",
    "Tours",
    "Applications",
    "Tour to Application Ratio",
    "Approvals",
]

LEAD_TO_APPT_GOAL = "Goal: 40-50%"
TOUR_TO_APP_GOAL = "Goal: 30%"


def get_previous_week(ref_date: date | None = None) -> tuple[date, date]:
    """Return (Monday, Sunday) of the previous week."""
    d = ref_date or date.today()
    # Go to Monday of current week, then subtract 7 days
    current_monday = d - timedelta(days=d.weekday())
    prev_monday = current_monday - timedelta(days=7)
    prev_sunday = prev_monday + timedelta(days=6)
    return prev_monday, prev_sunday


def week_label(monday: date, sunday: date) -> str:
    """e.g. 'Week April 27- May 3, 2026'"""
    if monday.month == sunday.month:
        return f"Week {monday.strftime('%B')} {monday.day}- {monday.strftime('%B')} {sunday.day}, {sunday.year}"
    return f"Week {monday.strftime('%B')} {monday.day}- {sunday.strftime('%B')} {sunday.day}, {sunday.year}"


def tab_name(monday: date) -> str:
    """e.g. 'Perf 5-4 - 5-10'"""
    sunday = monday + timedelta(days=6)
    return f"Perf {monday.month}-{monday.day} - {sunday.month}-{sunday.day}"
