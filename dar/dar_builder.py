"""
DAR Builder

Takes scraped Box Score daily data + Lead Stage data and builds the three DAR
sections as lists-of-lists ready for Google Sheets output.
"""

from datetime import date

from . import config as dar_config


def build_dar(
    daily_box_scores: list[dict],
    lead_stage: dict,
    week_start: date,
    week_end: date,
) -> dict:
    """
    Build all three DAR sections.

    Args:
        daily_box_scores: list of per-day dicts (index 0=Monday, 1=Tuesday, ...)
        lead_stage: dict with 'electronic' and 'phone' source breakdowns
        week_start: Monday of the week
        week_end: Sunday of the week

    Returns dict with keys:
      'daily_activity' - header + 7 day rows + total row (Total uses SUM formulas)
      'electronic'     - header + source rows
      'phone'          - header + source rows
    """
    return {
        "daily_activity": _build_daily_activity(daily_box_scores, week_start),
        "electronic": _build_lead_section("ELECTRONIC LEAD SOURCE DATA", lead_stage["electronic"]),
        "phone": _build_lead_section("PHONE CALL SOURCE DATA", lead_stage["phone"]),
    }


def _build_daily_activity(daily_data: list[dict], week_start: date) -> list[list[str]]:
    """
    Build the daily activity section with per-day data.
    Days with data get filled; future days stay blank.
    Total row uses SUM formulas referencing the day rows.
    """
    header = [
        "Day", "Date",
        "Tours (Affordable)", "Tours (Market)",
        "Approved", "Pending", "Cancelled", "Denied",
        "Apps Received", "Notes",
    ]

    days = dar_config.week_dates(week_start)

    rows = []
    for i, d in enumerate(days):
        date_str = f"{d.month}/{d.day}"
        row = [dar_config.DAY_NAMES[i], date_str, "", "", "", "", "", "", "", ""]

        # Fill with daily data if we have it
        if i < len(daily_data):
            day = daily_data[i]
            row[3] = str(day.get("tours", 0))        # Tours (Market)
            row[4] = str(day.get("approved", 0))      # Approved
            # row[5] = Pending (not in Box Score)
            row[6] = str(day.get("cancelled", 0))     # Cancelled
            row[7] = str(day.get("denied", 0))        # Denied
            row[8] = str(day.get("apps_received", 0)) # Apps Received

        rows.append(row)

    # Total row with SUM formulas
    # Data rows are in sheet rows 2-8 (row 1 is header)
    # Columns: C=Tours(Aff), D=Tours(Mkt), E=Approved, F=Pending,
    #          G=Cancelled, H=Denied, I=Apps Received
    total_row = ["Total", ""]
    for col in ["C", "D", "E", "F", "G", "H", "I"]:
        total_row.append(f"=SUM({col}2:{col}8)")
    total_row.append("")  # Notes

    return [header] + rows + [total_row]


def _build_lead_section(title: str, source_data: dict) -> list[list[str]]:
    """Build a lead source section (electronic or phone)."""
    header = [title, ""]
    sub_header = ["Source", "Count"]

    rows = []
    for src in dar_config.LEAD_SOURCES:
        count = source_data.get(src, 0)
        rows.append([src, str(count) if count else "0"])

    total = sum(source_data.get(src, 0) for src in dar_config.LEAD_SOURCES)
    total_row = ["Total", str(total)]

    return [header, sub_header] + rows + [total_row]


def format_dar_preview(dar_data: dict) -> str:
    """Format DAR data as readable text for dry-run output."""
    lines = []

    lines.append("=" * 70)
    lines.append("  DAILY ACTIVITY REPORT (DAR)")
    lines.append("=" * 70)

    lines.append("\n--- DAILY ACTIVITY ---")
    for row in dar_data["daily_activity"]:
        lines.append("  ".join(str(c).ljust(18) for c in row))

    lines.append("\n--- ELECTRONIC LEAD SOURCE DATA ---")
    for row in dar_data["electronic"]:
        lines.append("  ".join(str(c).ljust(22) for c in row))

    lines.append("\n--- PHONE CALL SOURCE DATA ---")
    for row in dar_data["phone"]:
        lines.append("  ".join(str(c).ljust(22) for c in row))

    return "\n".join(lines)
