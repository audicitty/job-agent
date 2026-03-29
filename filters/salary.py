"""
filters/salary.py
Parse salary/stipend strings and keep jobs within [MIN_SALARY, MAX_SALARY].
"""

import re
import sys
import os
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import config.settings as settings


def _parse_salary(salary_str: str) -> tuple[float | None, float | None]:
    """
    Returns (min_val, max_val) parsed from the salary string.
    Returns (None, None) if the salary is unknown / not disclosed (keep the job).
    Returns (-1, -1) if the job is explicitly unpaid (discard).

    Handles formats such as:
      ₹10,000 /month   → (10000, 10000)
      10k-20k           → (10000, 20000)
      15000 per month   → (15000, 15000)
      ₹ 10,000 - ₹ 20,000 → (10000, 20000)
      Unpaid            → (-1, -1)
      Not disclosed     → (None, None)
      Performance based → (None, None)
      ""                → (None, None)
    """
    if not salary_str:
        return (None, None)

    s = salary_str.lower().strip()

    # Explicit unpaid
    if "unpaid" in s:
        return (-1, -1)

    # Unknown / not disclosed / performance based → keep
    if any(kw in s for kw in ["not disclosed", "not mentioned", "performance", "negotiable", "as per"]):
        return (None, None)

    # Remove currency symbols and commas
    s = re.sub(r"[₹$,]", "", s)

    # Replace 'k' suffix with *1000 notation
    s = re.sub(r"(\d+(?:\.\d+)?)\s*k\b", lambda m: str(int(float(m.group(1)) * 1000)), s)

    # Find all numbers in the string
    numbers = re.findall(r"\d+(?:\.\d+)?", s)
    nums = [float(n) for n in numbers if float(n) > 0]

    if not nums:
        return (None, None)

    if len(nums) == 1:
        return (nums[0], nums[0])
    return (min(nums), max(nums))


def filter_by_salary(jobs: list[dict]) -> list[dict]:
    """Keep jobs whose salary overlaps with [MIN_SALARY, MAX_SALARY]."""
    filtered = []
    for job in jobs:
        try:
            lo, hi = _parse_salary(job.get("salary") or "")

            # Explicitly unpaid → discard
            if lo == -1 and hi == -1:
                continue

            # Not disclosed → keep
            if lo is None and hi is None:
                filtered.append(job)
                continue

            # Check overlap: job range [lo, hi] vs settings range [MIN, MAX]
            # Overlap exists when: lo <= MAX_SALARY AND hi >= MIN_SALARY
            if lo <= settings.MAX_SALARY and hi >= settings.MIN_SALARY:
                filtered.append(job)

        except Exception:
            # Salary parsing failure → keep the job
            filtered.append(job)

    return filtered
