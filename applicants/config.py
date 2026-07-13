"""Config for the applicant tracker scraper. Reuses rent_roll's CRM/login config."""
import os
from pathlib import Path
from dotenv import load_dotenv

PROJECT_ROOT = Path(__file__).parent.parent
load_dotenv(PROJECT_ROOT / ".env")

# Reused from rent_roll login
CRM_URL = os.getenv("CRM_URL", "")
CRM_USERNAME = os.getenv("CRM_USERNAME", "")
CRM_PASSWORD = os.getenv("CRM_PASSWORD", "")

# Sheet (separate from rent roll)
TRACKER_SHEET_ID = os.getenv("TRACKER_SHEET_ID", "")
APPLICATIONS_SHEET = os.getenv("TRACKER_APPLICATIONS_WORKSHEET", "APPLICATIONS")
MOVEINS_SHEET = os.getenv("TRACKER_MOVEINS_WORKSHEET", "MOVEINS")
GOOGLE_CREDENTIALS_PATH = PROJECT_ROOT / os.getenv(
    "GOOGLE_CREDENTIALS_PATH", "credentials/service_account.json"
)

# Agent dashboard URL (Angular SPA). Same host as the CRM login; defaults to CRM_URL.
DASHBOARD_URL = os.getenv("DASHBOARD_URL", "") or os.getenv("CRM_URL", "")

# 6 buckets in the Applicants tab, partitioned by pipeline
APPLICANT_BUCKETS = ["Application in Progress", "Non-Approved Applicants"]
MOVEIN_BUCKETS = ["Generate Lease", "Lease Sent", "Countersign Lease", "Needs Move In"]
ALL_BUCKETS = APPLICANT_BUCKETS + MOVEIN_BUCKETS

# Sheet column orders — must match Code.gs initializeApplicationsSheet / initializeMoveInsSheet
# Scraper-owned columns are starred (*); the rest are extension-owned and we never overwrite.
APPLICATIONS_COLUMNS = [
    "CRM Guest Card ID",          # A *
    "Applicant Name",             # B *
    "Unit Number",                # C *
    "Agent Assigned",             # D
    "Application Date",           # E *
    "Current Stage",              # F *
    "Employment Type",            # G
    "Documents Status",           # H
    "Two Dots Status",            # I
    "Manager Approval Status",    # J
    "Hours Since Update",         # K (formula in Apps Script)
    "Alert Level",                # L (formula)
    "Next Action",                # M (formula)
    "Internal Notes",             # N
    "CRM Status",                 # O *
    "Last Updated",               # P *
    "Last Updated By",            # Q
]

MOVEINS_COLUMNS = [
    "CRM Guest Card ID",          # A *
    "Resident Name",              # B *
    "Unit Number",                # C *
    "Agent Responsible",          # D
    "Approval Date",              # E
    "Move-In Date",               # F *
    "Days Until Move-In",         # G (formula)
    "Move-In Stage",              # H *
    "Checklist Progress",         # I
    "Critical Items Pending",     # J
    "Alert Level",                # K (formula)
    "Next Action",                # L (formula)
    "Lease Status",               # M *
    "Payment Status",             # N
    "Unit Prep Status",           # O
    "Welcome Email Sent",         # P
    "Internal Notes",             # Q
    "Last Updated",               # R *
    "Last Updated By",            # S
]

# Which columns the scraper is allowed to write (others are extension-owned)
APPLICATIONS_SCRAPER_FIELDS = {
    "CRM Guest Card ID", "Applicant Name", "Unit Number",
    "Application Date", "Current Stage", "CRM Status", "Last Updated",
}
MOVEINS_SCRAPER_FIELDS = {
    "CRM Guest Card ID", "Resident Name", "Unit Number",
    "Move-In Date", "Move-In Stage", "Lease Status", "Last Updated",
}

# Lease Status derivation per move-in bucket
BUCKET_TO_LEASE_STATUS = {
    "Generate Lease": "Pending Generation",
    "Lease Sent": "Sent — Awaiting Signature",
    "Countersign Lease": "Awaiting Countersign",
    "Needs Move In": "Signed — Ready for Move-In",
}

# Persistent browser state (shared with rent_roll for 2FA cookie)
BROWSER_STATE_DIR = PROJECT_ROOT / ".browser_state"
SCREENSHOT_DIR = PROJECT_ROOT / "screenshots"
LOG_DIR = PROJECT_ROOT / "logs"

PAGE_LOAD_TIMEOUT = 60000
