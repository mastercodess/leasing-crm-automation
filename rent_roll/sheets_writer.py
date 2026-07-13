"""
Google Sheets Writer Module

Merges:
- CRM IQ Unit Vacancy export (live occupancy, resident, rent, dates)
- Master Rent Roll (static: floor plan, SF, market rent, net effective, concessions, notes)

Outputs a combined rent roll to Google Sheets in the format agents are used to.
"""

import re
from datetime import datetime
from pathlib import Path

import gspread
import pandas as pd
from google.oauth2.service_account import Credentials

from . import config

# Pulled from applicants tracker so rent roll reflects pending applications
# *before* CRM IQ flips a unit's section header (which lags by hours/days).
_APPLICANTS_SHEET_ID = config.TRACKER_SHEET_ID
_APPLICATIONS_TAB = config.TRACKER_APPLICATIONS_WORKSHEET
_MOVEINS_TAB = config.TRACKER_MOVEINS_WORKSHEET

SCOPES = [
    "https://www.googleapis.com/auth/spreadsheets",
    "https://www.googleapis.com/auth/drive",
]

MASTER_RENT_ROLL_PATH = config.MASTER_RENT_ROLL_XLSX
MASTER_RENT_ROLL_PDF = config.MASTER_RENT_ROLL_PDF

# Units the user has explicitly told us to hardcode regardless of CRM status.
# Today this is just 553 (per user 2026-05-22: "553 is occupied, we can hardcode
# that status for this unit only").
HARDCODED_UNIT_STATUS = {
    "553": "Occupied",
}

# Units whose concession COLOR we pin regardless of Excel master / PDF, until
# the user says otherwise (user 2026-06-14: 541=4wks free, 547=6wks free).
# Hex must be a COLOR_LEGEND key. Applied last in load_master_colors() so it
# wins for every consumer (sort, Concession column, row color).
HARDCODED_UNIT_COLOR = {
    "547": "BF9000",  # 6wks Free Concession
    "541": "FF9900",  # 4wks Free Concession
}

# CRM IQ Applicants-tab dashboard buckets. These MUST mirror
# applicants/config.py (APPLICANT_BUCKETS / MOVEIN_BUCKETS) — the applicants
# scraper writes the raw bucket name into the tracker's stage column, and we
# classify on it here. Duplicated rather than imported so the rent-roll path
# doesn't pull in the applicants module's dotenv/CRM-login setup.
#   Lease-stage buckets  -> high-confidence hold (a lease exists / is in flight)
#   Non-Approved         -> a real submitted application (fee paid, pending screening)
#   Application in Progress -> noisy: often started-but-unpaid, NOT a real hold
_MOVEIN_BUCKETS = {"Generate Lease", "Lease Sent", "Countersign Lease", "Needs Move In"}
_NONAPPROVED_BUCKET = "Non-Approved Applicants"
_INPROGRESS_BUCKET = "Application in Progress"

# Status values that paint a row green (held / leased). Single source of truth so
# the two color sites (_get_effective_color + update_sheet) can't drift apart.
GREEN_STATUSES = {
    "Vacant Rented",
    "Vacant Rented Ready",
    "Applied",
    "Moving In",
    "Review Applicant Status",
}

# Final output columns - merging master + CRM live data
OUTPUT_COLUMNS = [
    "Unit #",
    "Floor-Plan Type",
    "Floor-Plan Name",
    "Unit Type",
    "Unit SF",
    "Balcony SF",
    "Total SF",
    "Market Rent",
    "Net Effective",
    "Resident Rent",
    "Status",
    "Resident",
    "Days Vacant",
    "Move In",
    "Lease From",
    "Lease To",
    "Concession",
    "Notes",
]


# Building units are 3-digit (1xx–5xx). Pull the leading unit number out of a
# cell that may be a plain "553", a float like 553.0, or an ANNOTATED value such
# as "406 (Flooded)" / "512 (Model)". Returns None for header/total/blank rows.
# This is the single guard against a stray annotation silently dropping a unit
# from the rent roll (root cause of 406/506 going missing — user 2026-06-10).
_UNIT_RE = re.compile(r"^\s*(\d{3})\b")


def _extract_unit_number(cell) -> str | None:
    if cell is None:
        return None
    if isinstance(cell, float):
        if cell != cell:  # NaN
            return None
        cell = int(cell)
    m = _UNIT_RE.match(str(cell).strip())
    return m.group(1) if m else None


def parse_pdf_rents(pdf_path: Path = MASTER_RENT_ROLL_PDF) -> dict[str, dict]:
    """Parse the PDF master rent roll and extract per-unit pricing.

    Returns { unit: { 'market_rent': int, 'net_effective': int | None } }.

    Row format variations:
      - Affordable (one dollar):  '208 ... $558'                  → market=558, net=558
      - N/A net effective:        '232 ... $2,170 N/A 8wks ...'   → market=2170, net=None
      - Standard (two dollars):   '330 ... $2,245 $1,870 ...'     → market=2245, net=1870
    """
    import re
    try:
        import pdfplumber
    except ImportError:
        print("[sheets] WARNING: pdfplumber not installed - skipping PDF rent override")
        return {}

    if not pdf_path.exists():
        print(f"[sheets] WARNING: PDF master not found at {pdf_path} - skipping PDF rent override")
        return {}

    out: dict[str, dict] = {}
    with pdfplumber.open(str(pdf_path)) as pdf:
        for page in pdf.pages:
            text = page.extract_text() or ""
            for line in text.split("\n"):
                m = re.match(r"^\s*(\d{3})\s+", line)
                if not m:
                    continue
                unit = m.group(1)

                tokens = line.split()
                market_idx = next(
                    (i for i, t in enumerate(tokens) if t.startswith("$")),
                    -1,
                )
                if market_idx < 0:
                    continue
                try:
                    market = int(tokens[market_idx].lstrip("$").replace(",", ""))
                except ValueError:
                    continue

                next_tok = tokens[market_idx + 1] if market_idx + 1 < len(tokens) else ""
                net_eff: int | None
                # Concession text starts right after Net Eff dollar / N/A / nothing
                concession_start_idx: int
                if next_tok.startswith("$"):
                    try:
                        net_eff = int(next_tok.lstrip("$").replace(",", ""))
                    except ValueError:
                        net_eff = None
                    concession_start_idx = market_idx + 2
                elif re.fullmatch(r"N/?A", next_tok, re.IGNORECASE):
                    net_eff = None
                    concession_start_idx = market_idx + 2
                elif next_tok == "":
                    net_eff = market
                    concession_start_idx = market_idx + 1
                else:
                    # Affordable single-$ row; rest is description text
                    net_eff = market
                    concession_start_idx = market_idx + 1

                concession_text = " ".join(tokens[concession_start_idx:]).strip()
                # Everything before Market Rent describes unit (incl. things
                # like "Mobility Unit/VLI", "Extremely Low Income", "Model Home")
                unit_descriptor = " ".join(tokens[:market_idx])

                color, label = _concession_to_color_label(concession_text, unit_descriptor)
                out[unit] = {
                    "market_rent": market,
                    "net_effective": net_eff,
                    "concession_text": concession_text,
                    "color_hex": color,
                    "concession_label": label,
                }
    print(f"[sheets] Parsed PDF master: {len(out)} units.")
    return out


def _concession_to_color_label(concession_text: str, unit_descriptor: str = "") -> tuple[str | None, str | None]:
    """Map a PDF row's concession text (and the unit-type words preceding Market
    Rent) to a (hex_color, legend_label) pair. Returns (None, None) if the row
    doesn't match any known pattern — caller should fall back to Excel master
    color.

    Priority order matters (most-specific first):
      Model Home > Affordable (VLI/ELI/etc.) > No concession/Lost leader >
      8wks > 6wks > 4wks
    """
    import re
    combined = f"{unit_descriptor} {concession_text}".lower()
    text_lower = concession_text.lower()

    # Model Home (only if explicitly stated; "Model Home" appears in unit_descriptor)
    if "model home" in combined:
        return ("00FFFF", "Model Home")

    # Affordable family — includes VLI, ELI, "as is", "affordable"
    if any(s in combined for s in (
        "extremely low income", "very low income", "mobility unit/vli",
        "affordable", "as is",
    )):
        return ("D8D8D8", "Affordable")

    # No concession / lost leader
    if "no concession" in text_lower or "lost leader" in text_lower:
        return ("1155CC", "No Concession")

    # Weeks-based concessions. Look at the concession text only (not descriptor).
    if re.search(r"\b8\s*wks?\b", text_lower):
        return ("FFFF00", "8wks Free Concession")
    if re.search(r"\b6\s*wks?\b", text_lower):
        return ("BF9000", "6wks Free Concession")
    if re.search(r"\b4\s*wks?\b", text_lower):
        return ("FF9900", "4wks Free Concession")

    return (None, None)


def load_master_rent_roll() -> pd.DataFrame:
    """Load the master rent roll static data (floor plans, SF, pricing, notes).

    Market Rent is sourced from the master rent roll PDF (config.MASTER_RENT_ROLL_PDF)
    — that's the team's source of truth for pricing. Everything else
    (floor plans, SF, cell-color logic, notes) continues from the Excel master.
    """
    raw = pd.read_excel(MASTER_RENT_ROLL_PATH, sheet_name="Amenity Based Pricing", header=None)

    rows = []
    for i in range(2, len(raw)):
        r = raw.iloc[i]
        unit = _extract_unit_number(r.iloc[0])
        if unit is None:
            continue
        rows.append({
            "Unit #": unit,
            "Floor-Plan Type": _clean(r.iloc[1]),
            "Floor-Plan Name": _clean(r.iloc[2]),
            "Unit Type": _clean(r.iloc[3]),
            "Unit SF": _clean(r.iloc[4]),
            "Balcony SF": _clean(r.iloc[5]),
            "Total SF": _clean(r.iloc[6]),
            "Market Rent": _to_num(r.iloc[7]),
            "Net Effective": _to_num(r.iloc[8]),
            "Notes": _clean(r.iloc[9]),
            "Concession": _clean(r.iloc[10]),
        })

    df = pd.DataFrame(rows)

    # Override Market Rent and Net Effective with the PDF master's values
    pdf_rents = parse_pdf_rents()
    rent_overrides = 0
    neteff_overrides = 0
    for i, row in df.iterrows():
        unit = str(row["Unit #"]).strip()
        if unit not in pdf_rents:
            continue
        info = pdf_rents[unit]
        df.at[i, "Market Rent"] = str(info["market_rent"])
        rent_overrides += 1
        if info["net_effective"] is not None:
            df.at[i, "Net Effective"] = str(info["net_effective"])
            neteff_overrides += 1
        else:
            df.at[i, "Net Effective"] = ""

    print(f"[sheets] Loaded master rent roll: {len(df)} units "
          f"(PDF override: Market Rent {rent_overrides}, Net Effective {neteff_overrides}).")
    return df


def parse_crm_export(file_path: Path) -> pd.DataFrame:
    """
    Parse the CRM IQ Unit Vacancy Excel export into unit-level rows.
    Extracts: unit #, resident info, rent, vacancy, dates, and vacancy status.
    """
    suffix = file_path.suffix.lower()
    if suffix in (".xlsx", ".xls"):
        raw = pd.read_excel(file_path, header=None)
    else:
        raw = pd.read_csv(file_path, header=None)

    # Find header row
    header_row = None
    for i, row in raw.iterrows():
        cell = str(row.iloc[0]).strip()
        if cell == "Unit" or cell == "Unit\nUnit":
            header_row = i
            break
    if header_row is None:
        header_row = 4

    data_start = header_row + 3
    current_status = ""
    rows = []

    for i in range(data_start, len(raw)):
        row = raw.iloc[i].tolist()
        first_cell = str(row[0]).strip() if pd.notna(row[0]) else ""

        if all(pd.isna(v) or str(v).strip() == "" for v in row):
            continue

        # Section header -> extract status. CRM IQ ships these section names:
        #   "Vacant Unrented Ready"   (empty, immediately leasable)
        #   "Vacant Unrented Not Ready" (empty, maintenance/turnover in progress)
        #   "Vacant Rented Ready"     (lease pending; applicant assigned to unit)
        #   "Occupied"                (resident moved in)
        # Order matters here: most-specific match first.
        if first_cell and not any(str(v).strip() not in ("", "nan") for v in row[1:6]):
            if "Vacant Unrented Not Ready" in first_cell:
                current_status = "Vacant Unrented Not Ready"
            elif "Vacant Unrented Ready" in first_cell:
                current_status = "Vacant Unrented Ready"
            elif "Vacant Unrented" in first_cell:
                current_status = "Vacant Unrented"
            elif "Vacant Rented Ready" in first_cell:
                current_status = "Vacant Rented Ready"
            elif "Vacant Rented" in first_cell:
                current_status = "Vacant Rented"
            elif "Occupied" in first_cell or "occupied" in first_cell:
                current_status = "Occupied"
            elif "Total" not in first_cell:
                current_status = first_cell.split("-")[-1].strip() if "-" in first_cell else first_cell
            continue

        # Skip total rows
        if "Total" in first_cell or "Count" in first_cell:
            continue

        # Data row
        if len(row) >= 12 and first_cell and first_cell not in ("", "nan"):
            unit_num = _extract_unit_number(first_cell)
            if unit_num is None:
                continue

            rows.append({
                "Unit #": unit_num,
                "CRM_Resident": _clean(row[3]),
                "Resident Rent": _to_num(row[4]),
                "CRM_Unit Rent": _to_num(row[5]),
                "Days Vacant": _to_num(row[7]),
                "Move In": _to_date(row[8]),
                "Lease From": _to_date(row[10]),
                "Lease To": _to_date(row[11]),
                "Status": current_status,
            })

    df = pd.DataFrame(rows)
    print(f"[sheets] Parsed CRM export: {len(df)} unit rows from {file_path.name}")
    return df


def load_applicants_tracker() -> dict:
    """Load pending applicants from the applicant tracker Sheet keyed by unit.
    Returns {unit_number: {"name": str, "stage": str, "guest_card": str}}.
    If two applicants share a unit they're co-applicants — we keep the first one
    we encounter (move-ins prioritized over applications, since they're further
    along the funnel)."""
    try:
        gc = gspread.service_account(filename=str(config.GOOGLE_CREDENTIALS_PATH))
        ss = gc.open_by_key(_APPLICANTS_SHEET_ID)
    except Exception as e:
        print(f"[sheets] WARNING: Could not load applicants tracker: {e}")
        return {}

    out: dict[str, dict] = {}

    # Move-ins first (closer to lease completion -> takes priority)
    try:
        ws = ss.worksheet(_MOVEINS_TAB)
        rows = ws.get_all_records()
        for r in rows:
            unit = str(r.get("Unit Number", "")).strip()
            if unit and unit not in out:
                out[unit] = {
                    "name": str(r.get("Resident Name", "")).strip(),
                    "stage": str(r.get("Move-In Stage", "")).strip(),
                    "guest_card": str(r.get("CRM Guest Card ID", "")).strip(),
                    "source": "movein",
                }
    except Exception as e:
        print(f"[sheets] WARNING: Could not read {_MOVEINS_TAB}: {e}")

    # Then applications (earlier in the funnel — only used if no move-in for that
    # unit). When a unit has multiple application rows, prefer a real submitted
    # application ("Non-Approved Applicants") over a noisy "Application in Progress"
    # one, so the unit is labeled "Applied" rather than "Review Applicant Status".
    try:
        ws = ss.worksheet(_APPLICATIONS_TAB)
        rows = ws.get_all_records()
        for r in rows:
            unit = str(r.get("Unit Number", "")).strip()
            if not unit:
                continue
            existing = out.get(unit)
            # A move-in always wins; never let an application overwrite it.
            if existing and existing["source"] == "movein":
                continue
            stage = str(r.get("Current Stage", "")).strip()
            entry = {
                "name": str(r.get("Applicant Name", "")).strip(),
                "stage": stage,
                "guest_card": str(r.get("CRM Guest Card ID", "")).strip(),
                "source": "application",
            }
            if existing is None:
                out[unit] = entry
            elif existing["stage"] != _NONAPPROVED_BUCKET and stage == _NONAPPROVED_BUCKET:
                # Upgrade an in-progress placeholder to the real submitted app.
                out[unit] = entry
    except Exception as e:
        print(f"[sheets] WARNING: Could not read {_APPLICATIONS_TAB}: {e}")

    print(f"[sheets] Applicants tracker: {len(out)} units have a pending applicant.")
    return out


def parse_export(file_path: Path) -> pd.DataFrame:
    """
    Merge master rent roll with CRM live data.
    Master provides: floor plan, SF, market rent, net effective, concessions, notes
    CRM Unit Vacancy report provides: status (MASTER for green vs. yellow),
        resident, actual rent, vacancy days, lease dates
    Applicants tracker enriches: relabels report-green units by pipeline stage
        (Applied / Moving In / Review Applicant Status) and promotes report-yellow
        units only when they sit in a high-confidence lease-stage bucket. It never
        flips a unit green on application-bucket noise.
    """
    master = load_master_rent_roll()
    crm = parse_crm_export(file_path)

    # Merge on Unit #. OUTER join (not left) so a unit present in the CRM Unit
    # Vacancy report is NEVER dropped just because it's absent from the master.
    # Combined with the loud warning below, this is the structural guarantee that
    # a future master typo/annotation can't silently hide a unit again.
    master_units = set(master["Unit #"].astype(str))
    crm_units = set(crm["Unit #"].astype(str)) if not crm.empty else set()
    missing_from_master = sorted(
        crm_units - master_units, key=lambda u: int(u) if u.isdigit() else 9999
    )
    if missing_from_master:
        print(
            f"[sheets] WARNING: {len(missing_from_master)} unit(s) are in the CRM export "
            f"but missing from the master rent roll: {', '.join(missing_from_master)}. "
            f"Still included (with blank master fields) — add/fix them in the master."
        )
    merged = master.merge(crm, on="Unit #", how="outer")

    # Build final output
    result = pd.DataFrame()
    result["Unit #"] = merged["Unit #"]
    result["Floor-Plan Type"] = merged["Floor-Plan Type"]
    result["Floor-Plan Name"] = merged["Floor-Plan Name"]
    result["Unit Type"] = merged["Unit Type"]
    result["Unit SF"] = merged["Unit SF"]
    result["Balcony SF"] = merged["Balcony SF"]
    result["Total SF"] = merged["Total SF"]
    result["Market Rent"] = merged["Market Rent"]
    result["Net Effective"] = merged["Net Effective"]
    result["Resident Rent"] = merged.get("Resident Rent", "")
    result["Status"] = merged.get("Status", "")
    result["Resident"] = merged.get("CRM_Resident", "")
    result["Days Vacant"] = merged.get("Days Vacant", "")
    result["Move In"] = merged.get("Move In", "")
    result["Lease From"] = merged.get("Lease From", "")
    result["Lease To"] = merged.get("Lease To", "")
    result["Concession"] = merged["Concession"]
    result["Notes"] = merged["Notes"]

    # Fill any NaN from the merge with empty strings
    result = result.fillna("")

    # Mark units not in CRM export as "Occupied" (CRM only shows vacants/rented)
    for i, row in result.iterrows():
        if row["Status"] == "" and row["Resident"] == "":
            result.at[i, "Status"] = "Occupied"

    # Hardcoded status overrides for specific units (user-managed exceptions).
    for unit, forced_status in HARDCODED_UNIT_STATUS.items():
        mask = result["Unit #"].astype(str).str.strip() == unit
        if mask.any():
            result.loc[mask, "Status"] = forced_status

    # Derive Concession text from the master cell color (user instruction
    # 2026-05-22: "figure out concessions solely based on color coding").
    # COLOR_LEGEND is defined at module level later in the file but is in scope
    # here because we're inside a function called at runtime.
    master_colors_for_concession = load_master_colors()
    for i, row in result.iterrows():
        unit = str(row["Unit #"]).strip()
        hex_color = master_colors_for_concession.get(unit)
        if hex_color and hex_color in COLOR_LEGEND:
            result.at[i, "Concession"] = COLOR_LEGEND[hex_color]

    # Categorize using the Unit Vacancy report as the MASTER source for green vs.
    # yellow, with the dashboard pipeline as enrichment only.
    #
    #   * The report's section decides held (green: "Vacant Rented*") vs.
    #     available (yellow: "Vacant Unrented*"). This is authoritative because
    #     the noisy "Application in Progress" bucket is full of incomplete /
    #     unpaid applications that do NOT put a unit on hold.
    #   * For report-green units we only RELABEL by pipeline stage:
    #       lease-stage bucket            -> "Moving In"
    #       Non-Approved Applicants       -> "Applied"
    #       Application-in-Progress / none-> "Review Applicant Status" (flag)
    #   * The ONLY case where the dashboard overrides the report: a report-yellow
    #     unit sitting in a high-confidence lease-stage bucket -> forced green
    #     "Moving In" (the report is lagging a lease that's already in flight).
    #     Application buckets never override report-yellow.
    applicants_by_unit = load_applicants_tracker()
    green_labeled = 0
    forced_green = 0
    review_flags = 0
    for i, row in result.iterrows():
        unit = str(row["Unit #"]).strip()
        status = str(row["Status"]).strip()
        applicant = applicants_by_unit.get(unit)
        bucket = applicant["stage"] if applicant else None
        is_lease_stage = bucket in _MOVEIN_BUCKETS

        # Occupied units have a real resident already — never reclassify.
        if status == "Occupied":
            continue

        if status.startswith("Vacant Rented"):
            # Report says held -> stays green; pick the descriptive label.
            if is_lease_stage:
                new_status = "Moving In"
            elif bucket == _NONAPPROVED_BUCKET:
                new_status = "Applied"
            else:  # only "Application in Progress", or no matching applicant
                new_status = "Review Applicant Status"
                review_flags += 1
            result.at[i, "Status"] = new_status
            green_labeled += 1
            if applicant and not str(row.get("Resident", "")).strip():
                result.at[i, "Resident"] = applicant["name"]

        elif status.startswith("Vacant Unrented"):
            # Report says available. Only a lease-stage bucket may promote it.
            if is_lease_stage:
                result.at[i, "Status"] = "Moving In"
                forced_green += 1
                if applicant and not str(row.get("Resident", "")).strip():
                    result.at[i, "Resident"] = applicant["name"]
            # Otherwise leave the "Vacant Unrented …" status untouched (yellow).

    print(
        f"[sheets] Applicant categorization: {green_labeled} report-green labeled, "
        f"{forced_green} forced green from lease bucket, {review_flags} flagged for review."
    )

    # Sort rows by color category (from master), then by unit number within each group
    master_colors = load_master_colors()

    # Priority order (top to bottom):
    # 1. 8wks free (FFFF00)
    # 2. 6wks free (BF9000)
    # 3. No concession (1155CC)
    # 4. Model Home (00FFFF)
    # 5. Affordable/Grey (D8D8D8)
    # 6. Affordable Selected by Prospect (EA9999)
    # 7. Rented - Vacant but Leased (93C47D)
    # 8. Occupied (A64D79)
    COLOR_SORT_ORDER = {
        "FFFF00": 0,   # 8wks free
        "BF9000": 1,   # 6wks free
        "1155CC": 2,   # No concession
        "00FFFF": 3,   # Model Home
        "D8D8D8": 4,   # Affordable
        "EA9999": 5,   # Affordable Selected by Prospect
        "93C47D": 6,   # Rented (Vacant but Leased)
        "A64D79": 7,   # Occupied
    }

    # Colors that are valid for vacant/available units (concessions + special)
    VACANT_VALID_COLORS = {"FFFF00", "BF9000", "FF9900", "1155CC", "00FFFF", "D8D8D8", "EA9999"}

    def _get_effective_color(unit: str, status: str) -> str:
        """Status is the authority for color category. We bucket the more
        specific statuses (Vacant Unrented Ready / Not Ready / Vacant Rented Ready
        / Applied / Moving In / Review Applicant Status) into the three existing
        color groups so the legend stays consistent."""
        color = master_colors.get(unit, "A64D79")

        # Held / leased / pipeline-labeled statuses -> green (see GREEN_STATUSES)
        if status in GREEN_STATUSES:
            return "93C47D"
        if status == "Occupied":
            return "A64D79"
        # Vacant Unrented family -> keep master color if valid, else default yellow
        if status.startswith("Vacant Unrented"):
            if color not in VACANT_VALID_COLORS:
                print(f"[sheets] WARNING: Unit {unit} is {status} but master color is "
                      f"{COLOR_LEGEND.get(color, color)} — defaulting to 8wks free (yellow). "
                      f"Update master if incorrect.")
                return "FFFF00"
        return color

    def sort_key(idx):
        unit = str(result.at[idx, "Unit #"]).strip()
        status = str(result.at[idx, "Status"]).strip()
        color = _get_effective_color(unit, status)
        priority = COLOR_SORT_ORDER.get(color, 7)
        unit_num = int(unit) if unit.isdigit() else 9999
        return (priority, unit_num)

    result = result.iloc[sorted(result.index, key=sort_key)].reset_index(drop=True)

    print(f"[sheets] Merged result: {len(result)} units ({len(result[result['Status'] != 'Occupied'])} vacant/rented)")
    return result


def _clean(val) -> str:
    if pd.isna(val) or str(val).strip() in ("", "nan"):
        return ""
    return str(val).strip()


def _to_num(val) -> str:
    if pd.isna(val) or str(val).strip() in ("", "nan"):
        return ""
    try:
        n = float(val)
        if n == int(n):
            return str(int(n))
        return f"{n:.2f}"
    except (ValueError, TypeError):
        return str(val).strip()


def _to_date(val) -> str:
    if pd.isna(val) or str(val).strip() in ("", "nan", "NaT"):
        return ""
    if isinstance(val, datetime):
        return val.strftime("%m/%d/%Y")
    try:
        dt = pd.to_datetime(str(val).strip())
        return dt.strftime("%m/%d/%Y")
    except Exception:
        return str(val).strip()


def connect_to_sheets():
    """Authenticate with Google Sheets using service account credentials."""
    creds = Credentials.from_service_account_file(
        str(config.GOOGLE_CREDENTIALS_PATH),
        scopes=SCOPES,
    )
    client = gspread.authorize(creds)
    return client


def load_master_colors() -> dict[str, str]:
    """
    Read per-unit background color from the Master Rent Roll Excel, then OVERLAY
    PDF-derived colors on top (PDF is the team's current source of truth for
    concession state — Excel cell colors lag). Returns {unit#: hex_color}.
    """
    import openpyxl

    wb = openpyxl.load_workbook(str(MASTER_RENT_ROLL_PATH))
    ws = wb["Amenity Based Pricing"]

    THEME_9_GREEN = "93C47D"

    colors: dict[str, str] = {}
    for row_num in range(3, ws.max_row + 1):
        cell = ws.cell(row=row_num, column=1)
        unit_str = _extract_unit_number(cell.value)
        if unit_str is None:
            continue

        fill = cell.fill
        if fill and fill.start_color:
            try:
                rgb = fill.start_color.rgb
                if isinstance(rgb, str) and rgb != "00000000":
                    colors[unit_str] = rgb[2:] if len(rgb) == 8 else rgb
                elif fill.start_color.theme == 9:
                    colors[unit_str] = THEME_9_GREEN
            except Exception:
                if fill.start_color.theme == 9:
                    colors[unit_str] = THEME_9_GREEN

    # Overlay PDF-derived colors (PDF wins for any unit whose concession text
    # maps to a known category). This is what fixes stale Excel cell colors
    # for units the team has re-concessioned in the PDF.
    pdf_data = parse_pdf_rents()
    pdf_overrides = 0
    for unit, info in pdf_data.items():
        if info.get("color_hex"):
            colors[unit] = info["color_hex"]
            pdf_overrides += 1
    if pdf_overrides:
        print(f"[sheets] Loaded master colors: Excel base + {pdf_overrides} PDF overrides.")

    # User-pinned color overrides — highest precedence (see HARDCODED_UNIT_COLOR).
    for unit, hex_color in HARDCODED_UNIT_COLOR.items():
        colors[unit] = hex_color

    return colors


# Google Sheets color format helpers
def _hex_to_gs_color(hex_color: str) -> dict:
    """Convert 6-char hex to Google Sheets API color dict (0-1 floats)."""
    r = int(hex_color[0:2], 16) / 255
    g = int(hex_color[2:4], 16) / 255
    b = int(hex_color[4:6], 16) / 255
    return {"red": r, "green": g, "blue": b}


# Color legend for the sheet header
COLOR_LEGEND = {
    "A64D79": "Occupied",
    "93C47D": "Rented (Vacant but Leased)",
    "FFFF00": "8wks Free Concession",
    "BF9000": "6wks Free Concession",
    "FF9900": "4wks Free Concession",
    "1155CC": "No Concession",
    "EA9999": "Affordable Selected by Prospect",
    "00FFFF": "Model Home",
    "D8D8D8": "Affordable",
}


def update_sheet(df: pd.DataFrame, worksheet_name: str | None = None) -> bool:
    """Overwrite the target Google Sheet worksheet with color-coded data."""
    worksheet_name = worksheet_name or config.RENT_ROLL_WORKSHEET

    print(f"[sheets] Connecting to Google Sheets...")
    client = connect_to_sheets()
    spreadsheet = client.open_by_key(config.GOOGLE_SHEET_ID)

    try:
        worksheet = spreadsheet.worksheet(worksheet_name)
    except gspread.WorksheetNotFound:
        worksheet = spreadsheet.add_worksheet(
            title=worksheet_name,
            rows=max(len(df) + 20, 250),
            cols=max(len(df.columns) + 2, 20),
        )

    worksheet.clear()

    headers = df.columns.tolist()
    rows = df.values.tolist()
    all_data = [headers] + [[str(cell) if cell != "" else "" for cell in row] for row in rows]

    # Ensure worksheet is large enough
    needed_rows = len(all_data) + 15
    needed_cols = len(headers) + 2
    if worksheet.row_count < needed_rows or worksheet.col_count < needed_cols:
        worksheet.resize(rows=needed_rows, cols=needed_cols)

    # Write data
    worksheet.update(range_name="A1", values=all_data)

    # Format header row
    worksheet.format("1:1", {
        "textFormat": {"bold": True},
        "backgroundColor": {"red": 0.2, "green": 0.2, "blue": 0.2},
        "textFormat": {"bold": True, "foregroundColor": {"red": 1, "green": 1, "blue": 1}},
    })

    # Freeze header row
    worksheet.freeze(rows=1)

    # Apply per-row color coding from master
    print("[sheets] Applying color coding...")
    master_colors = load_master_colors()

    # Build batch format requests (group consecutive rows with same color)
    num_cols = len(headers)
    col_letter = chr(ord("A") + num_cols - 1)  # Last column letter

    # gspread batch_format takes a list of (range, format) tuples
    format_requests = []
    for i, row in df.iterrows():
        unit = str(row["Unit #"]).strip()
        sheet_row = i + 2  # +1 for header, +1 for 1-indexed

        status = str(row.get("Status", "")).strip()

        # CRM status is the authority for color category — match _get_effective_color
        VACANT_OK = {"FFFF00", "BF9000", "FF9900", "1155CC", "00FFFF", "D8D8D8", "EA9999"}
        if status == "Occupied":
            hex_color = "A64D79"
        elif status in GREEN_STATUSES:
            # Report-held units (Vacant Rented) plus the pipeline labels
            # Applied / Moving In / Review Applicant Status — all green. Yellow
            # stays reserved for units agents can show today.
            hex_color = "93C47D"
        elif status.startswith("Vacant Unrented"):
            # Covers "Vacant Unrented", "Vacant Unrented Ready", "Vacant Unrented Not Ready"
            hex_color = master_colors.get(unit)
            if not hex_color or hex_color not in VACANT_OK:
                hex_color = "FFFF00"  # Default to 8wks free, warning logged during sort
        else:
            hex_color = master_colors.get(unit)

        if hex_color:
            gs_color = _hex_to_gs_color(hex_color)
            # Determine text color (white text on dark backgrounds)
            brightness = int(hex_color[0:2], 16) * 0.299 + int(hex_color[2:4], 16) * 0.587 + int(hex_color[4:6], 16) * 0.114
            text_color = {"red": 0, "green": 0, "blue": 0} if brightness > 128 else {"red": 1, "green": 1, "blue": 1}

            format_requests.append({
                "range": f"A{sheet_row}:{col_letter}{sheet_row}",
                "format": {
                    "backgroundColor": gs_color,
                    "textFormat": {"foregroundColor": text_color},
                },
            })

    if format_requests:
        worksheet.batch_format(format_requests)
        print(f"[sheets] Applied colors to {len(format_requests)} rows.")

    # Add color legend below the data
    legend_start = len(all_data) + 2
    worksheet.update_cell(legend_start, 1, "COLOR LEGEND:")
    worksheet.format(f"A{legend_start}", {"textFormat": {"bold": True}})

    legend_row = legend_start + 1
    legend_formats = []
    for hex_color, label in COLOR_LEGEND.items():
        worksheet.update_cell(legend_row, 1, label)
        gs_color = _hex_to_gs_color(hex_color)
        brightness = int(hex_color[0:2], 16) * 0.299 + int(hex_color[2:4], 16) * 0.587 + int(hex_color[4:6], 16) * 0.114
        text_color = {"red": 0, "green": 0, "blue": 0} if brightness > 128 else {"red": 1, "green": 1, "blue": 1}
        legend_formats.append({
            "range": f"A{legend_row}:C{legend_row}",
            "format": {"backgroundColor": gs_color, "textFormat": {"foregroundColor": text_color}},
        })
        legend_row += 1

    if legend_formats:
        worksheet.batch_format(legend_formats)

    # Timestamp
    timestamp = datetime.now().strftime("%m/%d/%Y %I:%M %p")
    worksheet.update_cell(legend_row + 1, 1, f"Last Updated: {timestamp}")

    print(f"[sheets] Updated '{worksheet_name}' with {len(df)} rows + color coding. Timestamp: {timestamp}")
    return True


def upload_rent_roll(file_path: Path) -> bool:
    """Full pipeline: parse + merge + upload to Google Sheets."""
    df = parse_export(file_path)

    if df.empty:
        print("[sheets] WARNING: No data to upload.")
        return False

    return update_sheet(df)
