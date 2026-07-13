"""
Upsert applicant/move-in rows into the applicant tracker spreadsheet.

Partitioned writes: scraper only touches scraper-owned columns
(see config.APPLICATIONS_SCRAPER_FIELDS / MOVEINS_SCRAPER_FIELDS).
Extension-owned columns (Agent, Documents Status, Notes, etc.) are never
overwritten — even if blank in the row update.
"""
from __future__ import annotations

from datetime import datetime
from typing import Iterable

import gspread
from gspread.utils import rowcol_to_a1

from . import config


def _client():
    return gspread.service_account(filename=str(config.GOOGLE_CREDENTIALS_PATH))


def _open_sheet(client, worksheet_name: str, headers: list[str]):
    """Open the worksheet, creating + initializing if missing."""
    ss = client.open_by_key(config.TRACKER_SHEET_ID)
    try:
        ws = ss.worksheet(worksheet_name)
    except gspread.WorksheetNotFound:
        ws = ss.add_worksheet(title=worksheet_name, rows=200, cols=len(headers))
        ws.update(values=[headers], range_name="A1")
        ws.format(f"A1:{rowcol_to_a1(1, len(headers))}", {"textFormat": {"bold": True}})
        ws.freeze(rows=1)
    return ws


def _ensure_headers(ws, expected_headers: list[str]) -> list[str]:
    """Ensure the first row matches expected headers; return current headers."""
    current = ws.row_values(1)
    if current[: len(expected_headers)] != expected_headers:
        ws.update(values=[expected_headers], range_name="A1")
        return expected_headers
    return current


def _index_existing(ws, id_column: int = 1) -> dict[str, int]:
    """Return {guest_card_id: row_number_1based}, skipping header."""
    col = ws.col_values(id_column)
    out: dict[str, int] = {}
    for i, val in enumerate(col[1:], start=2):
        v = (val or "").strip()
        if v:
            out[v] = i
    return out


def upsert_rows(
    rows: Iterable[dict],
    worksheet_name: str,
    headers: list[str],
    scraper_fields: set[str],
    id_field: str = "CRM Guest Card ID",
    prune_stale: bool = True,
    min_scrape_size_to_prune: int = 3,
) -> dict:
    """
    For each row dict (keys = column header names):
      - If a row with the same id_field exists: update only scraper_fields
      - Else: append a new row, populating scraper_fields and leaving extension-
              owned columns blank.

    If prune_stale is True (default) and the scrape returned at least
    min_scrape_size_to_prune rows, remove any existing tracker row whose
    id_field is NOT in the current scrape. This stops denied/archived
    applicants from lingering and leaking into downstream consumers
    (e.g. rent roll enrichment).

    Returns counts: {"created", "updated", "skipped", "pruned"}.
    """
    rows = list(rows)  # materialize since we iterate twice (set of GIDs + upsert)
    scraped_gids: set[str] = {
        (r.get(id_field) or "").strip() for r in rows if (r.get(id_field) or "").strip()
    }

    client = _client()
    ws = _open_sheet(client, worksheet_name, headers)
    _ensure_headers(ws, headers)
    existing = _index_existing(ws)

    now_iso = datetime.now().isoformat(timespec="seconds")
    counts = {"created": 0, "updated": 0, "skipped": 0, "pruned": 0}

    appends: list[list[str]] = []
    updates: list[dict] = []

    for row in rows:
        gid = (row.get(id_field) or "").strip()
        if not gid:
            counts["skipped"] += 1
            continue

        row.setdefault("Last Updated", now_iso)
        row["Last Updated"] = now_iso

        if gid in existing:
            row_num = existing[gid]
            for col_idx, header in enumerate(headers, start=1):
                if header not in scraper_fields:
                    continue
                value = row.get(header, "")
                if value == "" and header != "Last Updated":
                    continue
                a1 = rowcol_to_a1(row_num, col_idx)
                updates.append({"range": a1, "values": [[value]]})
            counts["updated"] += 1
        else:
            full = []
            for header in headers:
                if header in scraper_fields:
                    full.append(row.get(header, ""))
                else:
                    full.append("")
            appends.append(full)
            counts["created"] += 1

    if appends:
        ws.append_rows(appends, value_input_option="USER_ENTERED")
    if updates:
        ws.batch_update(updates, value_input_option="USER_ENTERED")

    # Prune rows whose GID is no longer in the scrape. Only run when the scrape
    # is non-trivially large — guards against a transient empty scrape wiping
    # the whole sheet.
    if prune_stale and len(scraped_gids) >= min_scrape_size_to_prune:
        stale_gids = [gid for gid in existing if gid not in scraped_gids]
        if stale_gids:
            # Delete in descending row order so earlier row numbers don't shift
            stale_rows_sorted = sorted(
                ((gid, existing[gid]) for gid in stale_gids),
                key=lambda x: x[1],
                reverse=True,
            )
            for gid, row_num in stale_rows_sorted:
                ws.delete_rows(row_num)
                counts["pruned"] += 1
                print(f"[sheet] pruned stale row in {worksheet_name}: gid={gid}")

    return counts


def upsert_applications(rows: Iterable[dict]) -> dict:
    return upsert_rows(
        rows,
        worksheet_name=config.APPLICATIONS_SHEET,
        headers=config.APPLICATIONS_COLUMNS,
        scraper_fields=config.APPLICATIONS_SCRAPER_FIELDS,
    )


def upsert_moveins(rows: Iterable[dict]) -> dict:
    return upsert_rows(
        rows,
        worksheet_name=config.MOVEINS_SHEET,
        headers=config.MOVEINS_COLUMNS,
        scraper_fields=config.MOVEINS_SCRAPER_FIELDS,
    )
