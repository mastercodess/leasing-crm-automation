"""
Performance Report Builder

Builds the weekly performance table with per-agent rows, totals, and ratio formulas.
"""

from datetime import date

from . import config as perf_config


def build_report(agent_data: list[dict], monday: date, sunday: date,
                 start_row: int = 1) -> list[list[str]]:
    """
    Build the performance report as a list of rows for Google Sheets.
    start_row is the sheet row where this section begins (for correct formula refs).
    """
    week = perf_config.week_label(monday, sunday)

    header1 = [week, "", "", perf_config.LEAD_TO_APPT_GOAL, "", "", perf_config.TOUR_TO_APP_GOAL, ""]
    header2 = list(perf_config.OUTPUT_COLUMNS)

    # First agent row is start_row + 2 (after header1 and header2)
    first_agent_row = start_row + 2

    agent_rows = []
    for i, agent in enumerate(perf_config.AGENTS):
        data = next((d for d in agent_data if d["agent"] == agent), None)
        if data:
            leads = data["unique_leads"]
            appts = data["appointments"]
            tours = data["first_shows"]
            apps = data["applications"]
            approvals = data["approvals"]
        else:
            leads = appts = tours = apps = approvals = 0

        r = first_agent_row + i
        lead_appt_ratio = f'=IF(B{r}=0,"",C{r}/B{r})'
        tour_app_ratio = f'=IF(E{r}=0,"",F{r}/E{r})'

        agent_rows.append([
            agent, leads, appts, lead_appt_ratio,
            tours, apps, tour_app_ratio, approvals,
        ])

    # Total row
    last_agent_row = first_agent_row + len(agent_rows) - 1
    t = last_agent_row + 1
    total_row = [
        "Total Team",
        f"=SUM(B{first_agent_row}:B{last_agent_row})",
        f"=SUM(C{first_agent_row}:C{last_agent_row})",
        f'=IF(B{t}=0,"",C{t}/B{t})',
        f"=SUM(E{first_agent_row}:E{last_agent_row})",
        f"=SUM(F{first_agent_row}:F{last_agent_row})",
        f'=IF(E{t}=0,"",F{t}/E{t})',
        f"=SUM(H{first_agent_row}:H{last_agent_row})",
    ]

    return [header1, header2] + agent_rows + [total_row]


def format_preview(rows: list[list[str]]) -> str:
    """Format for dry-run console output."""
    lines = ["=" * 80, "  WEEKLY TEAM PERFORMANCE REPORT", "=" * 80, ""]
    for row in rows:
        lines.append("  ".join(str(c).ljust(22) for c in row))
    return "\n".join(lines)
