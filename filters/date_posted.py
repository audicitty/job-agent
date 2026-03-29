"""
filters/date_posted.py
Keep only jobs posted within the window specified by settings.DATE_FILTER.
"""

import re
from datetime import datetime, timedelta
import sys
import os
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import config.settings as settings


# Map DATE_FILTER string → timedelta
_FILTER_MAP = {
    "24h": timedelta(hours=24),
    "3d":  timedelta(days=3),
    "1w":  timedelta(days=7),
    "1m":  timedelta(days=30),
}


def _parse_date_posted(text: str) -> datetime | None:
    """
    Convert a relative date string to an absolute datetime.
    Returns None if the string cannot be parsed (caller should keep the job).

    Handles:
      "just now"       → now
      "posted today"   → now (start of day)
      "3 hours ago"    → now - 3h
      "2 days ago"     → now - 2d
      "1 week ago"     → now - 7d
      "1 month ago"    → now - 30d
    """
    if not text:
        return None

    s = text.lower().strip()
    now = datetime.now()

    if "just now" in s or "moments ago" in s:
        return now
    if "today" in s:
        return now.replace(hour=0, minute=0, second=0, microsecond=0)

    # Generic: "N unit(s) ago"
    m = re.search(r"(\d+)\s*(second|minute|hour|day|week|month)s?\s*ago", s)
    if m:
        n = int(m.group(1))
        unit = m.group(2)
        delta_map = {
            "second": timedelta(seconds=n),
            "minute": timedelta(minutes=n),
            "hour":   timedelta(hours=n),
            "day":    timedelta(days=n),
            "week":   timedelta(weeks=n),
            "month":  timedelta(days=n * 30),
        }
        return now - delta_map[unit]

    # "posted X days ago" variant
    m2 = re.search(r"posted\s+(\d+)\s*(day|week|month)s?\s*ago", s)
    if m2:
        n = int(m2.group(1))
        unit = m2.group(2)
        delta_map = {
            "day":   timedelta(days=n),
            "week":  timedelta(weeks=n),
            "month": timedelta(days=n * 30),
        }
        return now - delta_map[unit]

    return None  # unparseable → keep


def filter_by_date(jobs: list[dict]) -> list[dict]:
    """Keep jobs posted within the window defined by settings.DATE_FILTER."""
    cutoff_delta = _FILTER_MAP.get(settings.DATE_FILTER, timedelta(days=7))
    cutoff = datetime.now() - cutoff_delta

    filtered = []
    for job in jobs:
        posted_dt = _parse_date_posted(job.get("date_posted") or "")
        if posted_dt is None:
            # Cannot parse → keep the job
            filtered.append(job)
        elif posted_dt >= cutoff:
            filtered.append(job)

    return filtered
