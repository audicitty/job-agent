"""
filters/mode.py
Keep jobs whose work mode matches any item in settings.WORK_MODES.
"""

import sys
import os
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import config.settings as settings


def filter_by_mode(jobs: list[dict]) -> list[dict]:
    """
    Case-insensitive match of job['mode'] against settings.WORK_MODES.
    """
    allowed = [m.lower() for m in settings.WORK_MODES]
    filtered = []
    for job in jobs:
        mode = (job.get("mode") or "").lower()
        if any(allowed_mode in mode or mode in allowed_mode for allowed_mode in allowed):
            filtered.append(job)
    return filtered
