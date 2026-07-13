"""DAR-specific configuration: lead sources, report URLs, week helpers."""

from datetime import date, timedelta

# CRM report paths (appended to CRM_BASE_URL)
BOX_SCORE_PATH = "/crmiqnet/content2/reports/boxscoresummary"
LEAD_STAGE_PATH = "/crmiqnet/content2/reports/leadstagesummary"

# Fixed lead source categories (output order)
LEAD_SOURCES = [
    "Apartments.com",
    "Zillow",
    "LDR",
    "Google Paid",
    "Property Website",
    "Other",
]

DAY_NAMES = ["Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday"]


def get_week_monday(ref_date: date | None = None) -> date:
    """Return the Monday of the week containing ref_date (default: today)."""
    d = ref_date or date.today()
    return d - timedelta(days=d.weekday())


def get_week_sunday(monday: date) -> date:
    """Return the Sunday ending the week that starts on monday."""
    return monday + timedelta(days=6)


def week_tab_name(monday: date) -> str:
    """Tab name like 'DAR 4-28 - 5-4'."""
    sunday = get_week_sunday(monday)
    return f"DAR {monday.month}-{monday.day} - {sunday.month}-{sunday.day}"


def week_dates(monday: date) -> list[date]:
    """Return [Monday, Tuesday, ..., Sunday] dates for the week."""
    return [monday + timedelta(days=i) for i in range(7)]
