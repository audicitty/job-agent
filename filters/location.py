"""
filters/location.py
Keep jobs whose location matches one of the configured cities,
OR whose work mode is remote / work-from-home.
"""

import sys
import os
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import config.settings as settings


_REMOTE_KEYWORDS = {"remote", "work from home", "wfh", "work-from-home"}


def filter_by_location(jobs: list[dict]) -> list[dict]:
    """
    Returns jobs that satisfy at least one of:
    1. The job's location field contains any city from settings.LOCATIONS (case-insensitive).
    2. The job's mode or location indicates Remote / Work from home.
    """
    allowed_cities = [c.lower() for c in settings.LOCATIONS]
    filtered = []

    for job in jobs:
        location_lower = (job.get("location") or "").lower()
        mode_lower     = (job.get("mode") or "").lower()

        # Check for remote / WFH in mode or location
        is_remote = any(kw in location_lower for kw in _REMOTE_KEYWORDS) or \
                    any(kw in mode_lower for kw in _REMOTE_KEYWORDS)

        # Check city match
        city_match = any(city in location_lower for city in allowed_cities)

        if is_remote or city_match:
            filtered.append(job)

    return filtered
