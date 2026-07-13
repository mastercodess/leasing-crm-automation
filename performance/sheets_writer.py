"""
Performance Report Sheets Writer

Writes weekly performance report to its own Google Sheet.
Each week adds a new section below the previous one (stacking format like the reference image).
"""

from datetime import datetime

import gspread

from rent_roll.sheets_writer import connect_to_sheets
from . import config as perf_config


def _get_month_tab_name(monday) -> str:
    """Tab name based on the month the week starts in, e.g. 'May 2026'."""
    return monday.strftime("%B %Y")


def _count_weeks_on_sheet(worksheet) -> int:
    """Count how many weekly sections exist by counting 'Week ' headers."""
    all_values = worksheet.get_all_values()
    return sum(1 for row in all_values if row and row[0].startswith("Week "))


def write_report(monday, sunday, agent_data: list[dict]) -> bool:
    """
    Write the performance report to the Google Sheet.
    Appends to the current month's tab. Creates a new tab when the current
    one has 4 weeks already.
    """
    from .builder import build_report

    print("[perf] Connecting to Google Sheets...")
    client = connect_to_sheets()
    spreadsheet = client.open_by_key(perf_config.GOOGLE_SHEET_ID)

    # Find or create the right tab
    tab_name = _get_month_tab_name(monday)
    try:
        worksheet = spreadsheet.worksheet(tab_name)
        week_count = _count_weeks_on_sheet(worksheet)
        if week_count >= 4:
            # This month's tab is full — start a new tab with a suffix
            tab_name = f"{tab_name} ({week_count // 4 + 1})"
            try:
                worksheet = spreadsheet.worksheet(tab_name)
            except Exception:
                worksheet = spreadsheet.add_worksheet(title=tab_name, rows=50, cols=10)
                print(f"[perf] Created new tab: '{tab_name}'")
        print(f"[perf] Using tab: '{tab_name}' ({week_count} weeks on sheet)")
    except Exception:
        worksheet = spreadsheet.add_worksheet(title=tab_name, rows=50, cols=10)
        print(f"[perf] Created new tab: '{tab_name}'")

    # Find the next empty row to append
    all_values = worksheet.get_all_values()
    next_row = len(all_values) + 2  # blank row between weeks
    if next_row < 2:
        next_row = 1

    # Build report with correct row references
    report_rows = build_report(agent_data, monday, sunday, start_row=next_row)

    # Ensure worksheet is large enough
    needed = next_row + len(report_rows) + 2
    if worksheet.row_count < needed:
        worksheet.resize(rows=needed, cols=10)

    # Write data with USER_ENTERED so formulas are interpreted
    range_name = f"A{next_row}"
    worksheet.update(range_name=range_name, values=report_rows, value_input_option="USER_ENTERED")

    # Formatting to match reference screenshot
    format_requests = []
    header1_row = next_row
    header2_row = next_row + 1
    first_agent = next_row + 2
    last_agent = first_agent + len(perf_config.AGENTS) - 1
    total_row = last_agent + 1

    # Week header row — yellow across, green for "Goal: 40-50%", magenta for "Goal: 30%"
    format_requests.append({
        "range": f"A{header1_row}:H{header1_row}",
        "format": {
            "backgroundColor": {"red": 1.0, "green": 1.0, "blue": 0.0},
            "textFormat": {"bold": True},
        },
    })
    format_requests.append({
        "range": f"D{header1_row}:D{header1_row}",
        "format": {"backgroundColor": {"red": 0.0, "green": 1.0, "blue": 0.0}},
    })
    format_requests.append({
        "range": f"G{header1_row}:G{header1_row}",
        "format": {"backgroundColor": {"red": 0.8, "green": 0.0, "blue": 0.8}},
    })

    # Column header row — white background, bold
    format_requests.append({
        "range": f"A{header2_row}:H{header2_row}",
        "format": {
            "backgroundColor": {"red": 1.0, "green": 1.0, "blue": 1.0},
            "textFormat": {"bold": True},
        },
    })

    # Agent data rows — pink/salmon background
    format_requests.append({
        "range": f"A{first_agent}:H{last_agent}",
        "format": {
            "backgroundColor": {"red": 1.0, "green": 0.85, "blue": 0.85},
        },
    })

    # Total row — yellow, bold
    format_requests.append({
        "range": f"A{total_row}:H{total_row}",
        "format": {
            "backgroundColor": {"red": 1.0, "green": 1.0, "blue": 0.0},
            "textFormat": {"bold": True},
        },
    })

    # Ratio columns — percentage format
    format_requests.append({
        "range": f"D{first_agent}:D{total_row}",
        "format": {"numberFormat": {"type": "PERCENT", "pattern": "0.00%"}},
    })
    format_requests.append({
        "range": f"G{first_agent}:G{total_row}",
        "format": {"numberFormat": {"type": "PERCENT", "pattern": "0.00%"}},
    })

    worksheet.batch_format(format_requests)

    week = perf_config.week_label(monday, sunday)
    print(f"[perf] Written '{week}' at row {next_row}.")
    return True
