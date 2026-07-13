"""
Discovery script for the CRM IQ agentdashboard pipeline view.

Goal: figure out the DOM layout of the Applicants tab buckets so we can plan
crm_scraper.py.

The dashboard URL doesn't change when navigating tabs/buckets (Angular client-
side state), so we have to interact with the DOM. This script:
  1. Logs in via the existing rent_roll persistent context
  2. Loads the agentdashboard
  3. Clears the per-agent filter (we want all agents)
  4. Clicks the "Applicants" tab
  5. For each of the 6 known bucket names, clicks it, screenshots, dumps
     the resulting table HTML
  6. Repeats for the "Residents" tab
"""

from __future__ import annotations

import re
from pathlib import Path
from datetime import datetime

from playwright.sync_api import sync_playwright

from rent_roll import config as rr_config
from rent_roll.crm_export import login, BROWSER_STATE_DIR


DASHBOARD_URL = rr_config.CRM_URL

# Exact bucket labels visible inside the Applicants tab
APPLICANTS_BUCKETS = [
    "Application in Progress",
    "Non-Approved Applicants",
    "Generate Lease",
    "Lease Sent",
    "Countersign Lease",
    "Needs Move In",
]

OUT_DIR = rr_config.PROJECT_ROOT / "applicants" / "discovery_out"


def _save(name: str, content: str) -> Path:
    p = OUT_DIR / name
    p.write_text(content, encoding="utf-8")
    return p


def try_clear_agent_filter(page) -> bool:
    """Click the X on the Agent chip if present. Returns True if cleared."""
    # The Agent chip looks like "<Agent Name> ×" in the top-right
    # The X is usually inside the chip; try a few likely selectors
    selectors = [
        '[aria-label*="Agent"] button[aria-label*="lear"]',
        '[aria-label*="Agent"] [class*="close"]',
        ':text("Agent") >> xpath=.. >> button',
        # Fallback: any X-looking icon near the word "Agent"
    ]
    for sel in selectors:
        try:
            el = page.locator(sel).first
            if el.is_visible(timeout=1000):
                el.click()
                page.wait_for_timeout(800)
                return True
        except Exception:
            continue
    # Last resort: click the visible X next to the agent chip via text proximity
    try:
        # Find a small button right after a chip containing the agent's name
        page.locator('mat-chip:near(:text("Agent"))').first.locator('button').click(timeout=1500)
        page.wait_for_timeout(800)
        return True
    except Exception:
        pass
    return False


def click_tab(page, tab_text: str) -> bool:
    """Click a top-level dashboard tab like 'Applicants'."""
    # The tab text includes a count e.g. "Applicants (8)"; match by leading word.
    candidates = [
        f'role=tab[name=/{re.escape(tab_text)}/i]',
        f'[role="tab"]:has-text("{tab_text}")',
        f'button:has-text("{tab_text}")',
        f'a:has-text("{tab_text}")',
        f'text=/{re.escape(tab_text)}\\s*\\(/i',
    ]
    for sel in candidates:
        try:
            el = page.locator(sel).first
            if el.is_visible(timeout=1500):
                el.click()
                page.wait_for_timeout(1500)
                return True
        except Exception:
            continue
    return False


def click_bucket(page, label: str) -> bool:
    """Click a stage row inside the Applicants/Residents panel."""
    # Buckets are list items with the label and a count on the right
    candidates = [
        f'text="{label}"',
        f':text("{label}")',
        f'li:has-text("{label}")',
        f'div:has-text("{label}"):not(:has(div:has-text("{label}")))',
    ]
    for sel in candidates:
        try:
            el = page.locator(sel).first
            if el.is_visible(timeout=1200):
                el.click()
                page.wait_for_timeout(2000)
                return True
        except Exception:
            continue
    return False


def dump_table(prefix: str, page) -> dict:
    """Dump first table on the page + count rows + sample hrefs."""
    info = {"tables_found": 0, "row_count": 0, "first_links": []}
    tables = page.locator("table").all()
    info["tables_found"] = len(tables)
    if not tables:
        return info
    try:
        outer = tables[0].evaluate("el => el.outerHTML")
        _save(f"{prefix}_table.html", outer[:80000])
    except Exception as e:
        _save(f"{prefix}_table_error.txt", str(e))

    # Row count
    try:
        info["row_count"] = tables[0].locator("tbody tr").count()
    except Exception:
        pass
    # Sample hrefs (looking for guest card links)
    try:
        links = tables[0].locator("a").all()[:10]
        for l in links:
            try:
                info["first_links"].append({
                    "text": (l.text_content() or "").strip()[:60],
                    "href": l.get_attribute("href") or "",
                })
            except Exception:
                pass
    except Exception:
        pass
    return info


def main(visible: bool = True):
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    rr_config.SCREENSHOT_DIR.mkdir(parents=True, exist_ok=True)

    findings: dict = {}

    with sync_playwright() as p:
        browser = p.chromium.launch_persistent_context(
            user_data_dir=str(BROWSER_STATE_DIR),
            headless=not visible,
            accept_downloads=True,
            viewport={"width": 1920, "height": 1080},
        )
        page = browser.pages[0] if browser.pages else browser.new_page()
        page.set_default_timeout(rr_config.PAGE_LOAD_TIMEOUT)

        try:
            print("[discovery] Logging in...")
            login(page, headless=not visible)

            print(f"[discovery] Navigating to {DASHBOARD_URL}")
            page.goto(DASHBOARD_URL, wait_until="domcontentloaded")
            page.wait_for_load_state("networkidle")
            page.wait_for_timeout(3000)
            page.screenshot(path=str(OUT_DIR / "00_dashboard_initial.png"), full_page=True)

            print("[discovery] Attempting to clear agent filter...")
            cleared = try_clear_agent_filter(page)
            print(f"[discovery]   agent filter cleared: {cleared}")
            page.wait_for_timeout(1500)
            page.screenshot(path=str(OUT_DIR / "01_after_clear_agent.png"), full_page=True)

            print("[discovery] Clicking Applicants tab...")
            tab_clicked = click_tab(page, "Applicants")
            print(f"[discovery]   tab clicked: {tab_clicked}")
            page.wait_for_timeout(2000)
            page.screenshot(path=str(OUT_DIR / "02_applicants_tab.png"), full_page=True)
            _save("02_applicants_tab.html", page.content())

            findings["applicants_tab_clicked"] = tab_clicked

            for i, bucket in enumerate(APPLICANTS_BUCKETS):
                print(f"[discovery] Clicking bucket: {bucket}")
                clicked = click_bucket(page, bucket)
                page.wait_for_timeout(2000)
                shot = OUT_DIR / f"10_bucket_{i:02d}_{bucket.replace(' ', '_')}.png"
                page.screenshot(path=str(shot), full_page=True)

                table_info = dump_table(f"11_bucket_{i:02d}_{bucket.replace(' ', '_')}", page)
                findings[bucket] = {"clicked": clicked, **table_info}
                print(
                    f"[discovery]   clicked={clicked}  "
                    f"tables={table_info['tables_found']}  "
                    f"rows={table_info['row_count']}  "
                    f"sample_links={len(table_info['first_links'])}"
                )

            # Save aggregated findings
            import json
            _save("99_findings.json", json.dumps(findings, indent=2))
            print(f"\n[discovery] Done. Inspect {OUT_DIR}")

        finally:
            browser.close()


if __name__ == "__main__":
    import sys
    visible = "--headless" not in sys.argv
    main(visible=visible)
