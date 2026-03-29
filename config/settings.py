# ============================================================
#  config/settings.py  — All user preferences live here.
#  Fill in your details before running main.py
# ============================================================

# ------------------------------------------------------------------
# Internshala credentials
# ------------------------------------------------------------------
INTERNSHALA_EMAIL = "your_email@example.com"
INTERNSHALA_PASSWORD = "your_password"

# ------------------------------------------------------------------
# Search keywords — agent will search each of these on Internshala
# ------------------------------------------------------------------
SEARCH_KEYWORDS = [
    "software engineer",
    "backend developer",
    "frontend developer",
    "full stack developer",
    "python developer",
    "react developer",
    "AI engineer",
    "ML engineer",
    "web developer",
    "app developer",
]

# ------------------------------------------------------------------
# Location filter — keep jobs in these cities (or Remote / WFH)
# ------------------------------------------------------------------
LOCATIONS = ["Gurgaon", "Noida", "Delhi", "Mumbai", "Bangalore", "Remote"]

# ------------------------------------------------------------------
# Work mode filter
# ------------------------------------------------------------------
WORK_MODES = ["Remote", "Hybrid", "Work from home", "In office"]

# ------------------------------------------------------------------
# Salary / stipend range (INR / month)
# ------------------------------------------------------------------
MIN_SALARY = 5000
MAX_SALARY = 30000

# ------------------------------------------------------------------
# Date-posted filter
# Options: "24h"  → last 24 hours
#          "3d"   → last 3 days
#          "1w"   → last 7 days
#          "1m"   → last 30 days
# ------------------------------------------------------------------
DATE_FILTER = "1w"

# ------------------------------------------------------------------
# Job types to search
# ------------------------------------------------------------------
JOB_TYPES = ["internship", "job"]

# ------------------------------------------------------------------
# Minimum TF-IDF cosine similarity score (0-100) to consider a match
# ------------------------------------------------------------------
MIN_SCORE = 60

# ------------------------------------------------------------------
# Hard limits per run
# ------------------------------------------------------------------
MAX_APPLY_PER_RUN = 20
MAX_PAGES_PER_KEYWORD = 5

# ------------------------------------------------------------------
# Companies to skip (exact or partial name match, case-insensitive)
# ------------------------------------------------------------------
BLACKLISTED_COMPANIES = []
