"""
DAR Sheets Writer

Creates/overwrites a weekly DAR tab in the shared Google Sheet.
Writes three sections: Daily Activity, Electronic Leads, Phone Leads.
"""

from datetime import date, datetime

import gspread

from rent_roll import config as base_config
from rent_roll.sheets_writer import connect_to_sheets
from . import config as dar_config


def write_dar_tab(week_start: date, dar_data: dict) -> bool:
    """
    Write DAR data to a new/existing weekly tab.

    Args:
        week_start: Monday of the target week
        dar_data: dict with 'daily_activity', 'electronic', 'phone' sections
    Returns:
        True on success
    """
    tab_name = dar_config.week_tab_name(week_start)
    sheet_id = base_config.GOOGLE_SHEET_ID

    print(f"[dar] Connecting to Google Sheets...")
    client = connect_to_sheets()
    spreadsheet = client.open_by_key(sheet_id)

    # Create or get worksheet
    try:
        worksheet = spreadsheet.worksheet(tab_name)
        worksheet.clear()
        print(f"[dar] Cleared existing tab: '{tab_name}'")
    except gspread.WorksheetNotFound:
        worksheet = spreadsheet.add_worksheet(title=tab_name, rows=40, cols=12)
        print(f"[dar] Created new tab: '{tab_name}'")

    # Layout: Daily Activity at top, then a gap, then Electronic and Phone side by side
    daily = dar_data["daily_activity"]
    electronic = dar_data["electronic"]
    phone = dar_data["phone"]

    # --- Section 1: Daily Activity (starts at A1) ---
    # Use USER_ENTERED so SUM formulas in the Total row are interpreted
    worksheet.update(range_name="A1", values=daily, value_input_option="USER_ENTERED")

    # --- Section 2: Electronic leads (starts 2 rows below daily activity) ---
    elec_start_row = len(daily) + 3
    worksheet.update(range_name=f"A{elec_start_row}", values=electronic)

    # --- Section 3: Phone leads (same starting row, offset to the right) ---
    # Place phone data starting at column E (leaves a column gap)
    worksheet.update(range_name=f"E{elec_start_row}", values=phone)

    # --- Formatting ---
    format_requests = []

    # Bold the Daily Activity header row
    format_requests.append({
        "range": "A1:J1",
        "format": {
            "textFormat": {"bold": True},
            "backgroundColor": {"red": 0.2, "green": 0.2, "blue": 0.2},
            "textFormat": {"bold": True, "foregroundColor": {"red": 1, "green": 1, "blue": 1}},
        },
    })

    # Bold the Total row in daily activity (last row)
    total_row = len(daily)
    format_requests.append({
        "range": f"A{total_row}:J{total_row}",
        "format": {"textFormat": {"bold": True}},
    })

    # Bold electronic section headers
    format_requests.append({
        "range": f"A{elec_start_row}:B{elec_start_row}",
        "format": {
            "textFormat": {"bold": True},
            "backgroundColor": {"red": 0.85, "green": 0.92, "blue": 1.0},
        },
    })
    format_requests.append({
        "range": f"A{elec_start_row + 1}:B{elec_start_row + 1}",
        "format": {"textFormat": {"bold": True}},
    })

    # Bold electronic total row
    elec_total_row = elec_start_row + len(electronic) - 1
    format_requests.append({
        "range": f"A{elec_total_row}:B{elec_total_row}",
        "format": {"textFormat": {"bold": True}},
    })

    # Bold phone section headers
    format_requests.append({
        "range": f"E{elec_start_row}:F{elec_start_row}",
        "format": {
            "textFormat": {"bold": True},
            "backgroundColor": {"red": 1.0, "green": 0.92, "blue": 0.85},
        },
    })
    format_requests.append({
        "range": f"E{elec_start_row + 1}:F{elec_start_row + 1}",
        "format": {"textFormat": {"bold": True}},
    })

    # Bold phone total row
    phone_total_row = elec_start_row + len(phone) - 1
    format_requests.append({
        "range": f"E{phone_total_row}:F{phone_total_row}",
        "format": {"textFormat": {"bold": True}},
    })

    worksheet.batch_format(format_requests)

    # Freeze header row
    worksheet.freeze(rows=1)

    # Timestamp at the bottom
    ts_row = max(elec_start_row + len(electronic), elec_start_row + len(phone)) + 2
    timestamp = datetime.now().strftime("%m/%d/%Y %I:%M %p")
    worksheet.update_cell(ts_row, 1, f"Last Updated: {timestamp}")

    print(f"[dar] DAR tab '{tab_name}' written successfully. Timestamp: {timestamp}")
    return True
