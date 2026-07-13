"""
Performance Report Scraper

Scrapes Lead Stage Summary with Summary Type = Property/Agent
to get per-agent metrics: Unique Leads, Appointments, First Shows, Applications, Approvals.
"""

from datetime import date
from playwright.sync_api import Page, TimeoutError as PlaywrightTimeout

from rent_roll import config as base_config
from rent_roll.crm_export import _screenshot
from dar.crm_scraper import (
    _set_property_filter, _fill_date, _click_display, _zoom_out,
    _ensure_summary_type,
)
from dar import config as dar_config
from . import config as perf_config


def scrape_agent_performance(page: Page, from_date: date, to_date: date) -> list[dict]:
    """
    Navigate to Lead Stage Summary with Property/Agent summary type,
    set date range, display, and scrape per-agent data.
    Returns list of dicts with agent name and metrics.
    """
    report_url = base_config.CRM_BASE_URL + dar_config.LEAD_STAGE_PATH
    print(f"[perf] Navigating to Lead Stage: {report_url}")
    page.goto(report_url, wait_until="domcontentloaded")
    page.wait_for_load_state("networkidle")
    page.wait_for_timeout(5000)
    _zoom_out(page)

    # Set filters
    _set_property_filter(page)
    page.keyboard.press("Escape")
    page.wait_for_timeout(500)
    _ensure_summary_type(page, required_text="Agent")
    page.keyboard.press("Escape")
    page.wait_for_timeout(500)
    _fill_date(page, "#ycFilters-addNewFilter-dateRange-startDate", from_date)
    _fill_date(page, "#ycFilters-addNewFilter-dateRange-endDate", to_date)
    page.wait_for_timeout(1000)
    _screenshot(page, "perf_01_filters")
    _click_display(page)
    page.wait_for_timeout(3000)
    _screenshot(page, "perf_02_displayed")

    # Scrape the table
    table_data = page.evaluate("""() => {
        const rows = [];
        document.querySelectorAll('table tr').forEach(tr => {
            const cells = Array.from(tr.querySelectorAll('td, th'))
                .map(c => c.textContent.trim());
            if (cells.length > 0) rows.push(cells);
        });
        return rows;
    }""")

    print(f"[perf] Table rows: {len(table_data)}")
    return _parse_agent_data(table_data)


def _parse_agent_data(rows: list[list[str]]) -> list[dict]:
    """Parse Lead Stage table into per-agent performance dicts."""
    # Find header row to map columns
    header_idx = {}
    for row in rows:
        row_lower = [c.lower().strip() for c in row]
        if "unique leads" in row_lower or "first shows" in row_lower:
            for i, col in enumerate(row):
                header_idx[col.lower().strip()] = i
            break

    if not header_idx:
        print("[perf] WARNING: Could not find header row in table.")
        return []

    # Map to the columns we need
    col_map = {
        "unique_leads": _find_col_fuzzy(header_idx, "unique leads"),
        "appointments": _find_col_fuzzy(header_idx, "appointments"),
        "first_shows": _find_col_fuzzy(header_idx, "first"),
        "applications": _find_col_fuzzy(header_idx, "applications"),
        "approvals": _find_col_fuzzy(header_idx, "approvals"),
    }

    # The agent name is in the second column (first is Property Name)
    agent_col = _find_col_fuzzy(header_idx, "agent")
    if agent_col < 0:
        agent_col = 1

    print(f"[perf] Column mapping: {col_map}, agent_col={agent_col}")

    # Extract per-agent data
    results = []
    for row in rows:
        if len(row) <= agent_col:
            continue
        agent_name = row[agent_col].strip()
        if not agent_name or agent_name.lower() in ("total", "grand total", "agent", "agent assigned"):
            continue
        # Skip header-like rows
        if agent_name.lower() in ("property name", ""):
            continue

        # Match to known agents
        matched_agent = _match_agent(agent_name)
        if not matched_agent:
            continue

        data = {
            "agent": matched_agent,
            "unique_leads": _safe_int_from_row(row, col_map["unique_leads"]),
            "appointments": _safe_int_from_row(row, col_map["appointments"]),
            "first_shows": _safe_int_from_row(row, col_map["first_shows"]),
            "applications": _safe_int_from_row(row, col_map["applications"]),
            "approvals": _safe_int_from_row(row, col_map["approvals"]),
        }
        print(f"[perf] {matched_agent}: Leads={data['unique_leads']} Appts={data['appointments']} "
              f"Tours={data['first_shows']} Apps={data['applications']} Approved={data['approvals']}")
        results.append(data)

    return results


def _find_col_fuzzy(header_idx: dict, keyword: str) -> int:
    """Find column index by partial/fuzzy match on header text."""
    # Exact match first
    if keyword in header_idx:
        return header_idx[keyword]
    # Partial match (handles line breaks, extra whitespace)
    for col_name, idx in header_idx.items():
        if keyword in col_name.replace("\n", " ").replace("\xa0", " "):
            return idx
    return -1


def _match_agent(name: str) -> str | None:
    """Match a CRM agent name to our known agents list."""
    name_lower = name.lower()
    for agent in perf_config.AGENTS:
        if agent.lower() in name_lower:
            return agent
    return None


def _safe_int_from_row(row: list[str], idx: int) -> int:
    if idx < 0 or idx >= len(row):
        return 0
    try:
        return int(float(row[idx].replace(",", "").strip()))
    except (ValueError, AttributeError):
        return 0
