"""Settings for TRMS - T Mobile Resource Management System."""
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent
DATA_DIR = BASE_DIR / "data"
SOURCE_DIR = DATA_DIR / "source"       # put the Mphasis (MPL) + client Excel files here
DB_FILE = DATA_DIR / "trms.db"         # built automatically from the Excel files
META_DB = DATA_DIR / "meta.db"         # search history (survives data reloads)
FRONTEND_DIR = BASE_DIR.parent / "frontend"

APP_TITLE = "TRMS - T Mobile Resource Management System"
MAX_UPLOAD_MB = 50
HISTORY_LIMIT = 10                     # how many recent searches are remembered
MAX_RESULT_ROWS = 5000
SUGGEST_LIMIT = 8

HOST = "127.0.0.1"
PORT = 5000
DEBUG = False   # keep False: the debug reloader would restart the server whenever data files change

# Table columns, in the order of the UI sheet.
#   key, label, group ("mph" = Mphasis data, "cli" = client data, "rem" = neutral), kind
COLUMNS = [
    ("emp_no", "EMPLOYEE NUMBER", "mph", "text"),
    ("emp_name", "EMPLOYEE NAME", "mph", "text"),
    ("doj", "DATE OF JOINING", "mph", "date"),
    ("email", "EMAIL ADDRESS", "mph", "text"),
    ("location", "EMPLOYEE LOCATION", "mph", "text"),
    ("country", "RESOURCE COUNTRY", "mph", "text"),
    ("emp_type", "EMPLOYEE TYPE", "mph", "text"),
    ("onsite_offshore", "RESOURCE ONSITE OFFSHORE", "mph", "text"),
    ("billing_rate", "BILLING RATE", "mph", "num"),
    ("grade", "GRADE", "mph", "text"),
    ("billing_client", "BILLING CLIENT NAME", "mph", "text"),
    ("end_client", "END CLIENT", "mph", "text"),
    ("project_id", "PROJECT ID", "mph", "text"),
    ("project_name", "PROJECT NAME", "mph", "text"),
    ("emp_category", "EMPLOYEE CATEGORY", "mph", "text"),
    ("project_release", "PROJECT RELEASE DATE", "mph", "date"),
    ("supervisor", "SUPERVISOR NAME", "mph", "text"),
    ("remarks", "Remarks", "rem", "text"),
    ("ntid", "NTID", "cli", "text"),
    ("fg_status", "FG Status", "cli", "text"),
    ("cw", "CW #", "cli", "text"),
    ("sow", "SOW", "cli", "text"),
    ("loc_code", "Loc Code", "cli", "text"),
    ("sap_role", "TMO SAP Role", "cli", "text"),
    ("tech_skill", "Tech Skill", "cli", "text"),
    ("end_date", "End Date", "cli", "date"),
    ("fg_manager", "TMO FG Manager", "cli", "text"),
    ("tmo_email", "TMO EMAIL", "cli", "text"),
]
COLUMN_KEYS = [c[0] for c in COLUMNS]

# Sidebar filters: request key -> (database column, label shown in history)
FILTER_FIELDS = {
    "project_id": ("project_id", "Project ID"),
    "project_name": ("project_name", "Project"),
    "end_client": ("end_client", "End client"),
    "location": ("location", "Location"),
    "grade": ("grade", "Level"),
}
