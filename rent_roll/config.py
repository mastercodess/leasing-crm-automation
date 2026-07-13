import os
from pathlib import Path
from dotenv import load_dotenv

# Load .env from project root
PROJECT_ROOT = Path(__file__).parent.parent
load_dotenv(PROJECT_ROOT / ".env")

# CRM IQ / Yardi Elevate Settings
CRM_URL = os.getenv("CRM_URL", "")
CRM_USERNAME = os.getenv("CRM_USERNAME", "")
CRM_PASSWORD = os.getenv("CRM_PASSWORD", "")

# Derive base URL from the dashboard URL
# e.g. https://<tenant>.elevate.cafe/crmiqnet/content2/dashboard/agentdashboard
#   -> base: https://<tenant>.elevate.cafe
_url_parts = CRM_URL.split("/")
CRM_BASE_URL = "/".join(_url_parts[:3]) if len(_url_parts) >= 3 else CRM_URL

# Google Sheets Settings
GOOGLE_SHEET_ID = os.getenv("GOOGLE_SHEET_ID", "")
GOOGLE_CREDENTIALS_PATH = PROJECT_ROOT / os.getenv("GOOGLE_CREDENTIALS_PATH", "credentials/service_account.json")
RENT_ROLL_WORKSHEET = os.getenv("RENT_ROLL_WORKSHEET", "Rent Roll")

# Applicant tracker workbook (enrichment source for pending applications, read by
# the rent roll so it reflects paid holds before CRM IQ flips the unit's section).
TRACKER_SHEET_ID = os.getenv("TRACKER_SHEET_ID", "")
TRACKER_APPLICATIONS_WORKSHEET = os.getenv("TRACKER_APPLICATIONS_WORKSHEET", "APPLICATIONS")
TRACKER_MOVEINS_WORKSHEET = os.getenv("TRACKER_MOVEINS_WORKSHEET", "MOVEINS")

# Master rent roll source files (user-maintained; paths relative to project root).
MASTER_RENT_ROLL_XLSX = PROJECT_ROOT / os.getenv("MASTER_RENT_ROLL_XLSX", "data/master_rent_roll.xlsx")
MASTER_RENT_ROLL_PDF = PROJECT_ROOT / os.getenv("MASTER_RENT_ROLL_PDF", "data/master_rent_roll.pdf")

# File paths
DOWNLOAD_DIR = PROJECT_ROOT / os.getenv("DOWNLOAD_DIR", "downloads")
SCREENSHOT_DIR = PROJECT_ROOT / "screenshots"

# Timeouts (milliseconds)
PAGE_LOAD_TIMEOUT = 60000
EXPORT_TIMEOUT = 120000
LOGIN_TIMEOUT = 30000

# Property / Yardi tenant identifiers used to drive report filters and the Yardi
# role + database picker. Real values live in .env (git-ignored); see .env.example.
PROPERTY_NAME = os.getenv("PROPERTY_NAME", "")
# Short token typed into the property autocomplete (defaults to the first word of
# PROPERTY_NAME, e.g. "Maple Court Apartments" -> "Maple").
PROPERTY_SEARCH_TOKEN = os.getenv("PROPERTY_SEARCH_TOKEN", "") or (PROPERTY_NAME.split()[0] if PROPERTY_NAME else "")
# Yardi database + role labels clicked on the voyagerselection / role picker.
CRM_DB_NAME = os.getenv("CRM_DB_NAME", "")
CRM_ROLE_NAME = os.getenv("CRM_ROLE_NAME", "")

# CRM IQ / Yardi Elevate Navigation Selectors
CRM_SELECTORS = {
    # Login page
    "login_username": 'input[name="Username"]:visible, input[id="Username"]:visible, input[name="username"]:visible, input[name="email"]:visible, input[type="email"]:visible, input[type="text"]:not([name="property"]):not([readonly]):visible',
    "login_password": 'input[name="Password"], input[id="Password"], input[name="password"], input[type="password"]',
    "login_submit": 'button[type="submit"], input[type="submit"], button:has-text("Login"), button:has-text("Sign In"), button:has-text("Log In"), #loginButton',

    # Top nav bar: Reports dropdown
    "nav_reports_menu": 'a:has-text("Reports"), button:has-text("Reports")',

    # Inside Reports dropdown: Unit Vacancy under Property section
    "nav_unit_vacancy_link": 'a:has-text("Unit Vacancy")',

    # Report page controls
    "report_property_dropdown": f'select:near(:text("Property")), [aria-label*="Property"], select:has(option:has-text("{PROPERTY_SEARCH_TOKEN}"))',
    "report_to_date": 'input:near(:text("To Date")), input:near(:text("to date")), input[name*="date"], input[name*="Date"]',
    "report_display_button": 'button:has-text("Display"), input[value="Display"], a:has-text("Display")',

    # Export controls
    "export_button": 'button:has-text("Export"), a:has-text("Export"), button:has-text("Download"), [title="Export"], img[alt="Export"], select:has(option:has-text("Excel"))',
    "export_excel_option": 'a:has-text("Excel"), button:has-text("Excel"), option:has-text("Excel"), option[value*="xls"]',
    "export_pdf_option": 'a:has-text("PDF"), button:has-text("PDF"), option:has-text("PDF")',

    # Loading indicators
    "loading_spinner": '.loading, .spinner, [class*="loading"], [class*="progress"]',
    "report_table": 'table, .report-content, [class*="report"], .grid, [class*="grid"]',
}

# Expected rent roll columns (standard Yardi rent roll)
# Will be updated after first successful export
RENT_ROLL_COLUMNS = [
    "Unit",
    "Unit Type",
    "Sq Ft",
    "Resident",
    "Market Rent",
    "Actual Rent",
    "Lease Start",
    "Lease End",
    "Move In",
    "Move Out",
    "Status",
    "Balance",
]
