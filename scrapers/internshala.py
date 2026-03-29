"""
scrapers/internshala.py
Scrapes internship and job listings from Internshala using Playwright (async).

SESSION STRATEGY
----------------
Internshala triggers a CAPTCHA for automated browsers, so we use a *persistent
browser context* (stored in browser_session/).  The user logs in manually once;
every subsequent run reuses the saved session automatically.

SPEED STRATEGY
--------------
Each listing card on the search page already contains a short job description
snippet (.about_job .text).  We use that for TF-IDF scoring so we never need
to load 1500+ individual detail pages upfront.  Detail pages are fetched only
for the final matched jobs.
"""

import asyncio
import os
import random
import re
from typing import Optional

from playwright.async_api import async_playwright, Page, BrowserContext, TimeoutError as PWTimeout

import sys
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import config.settings as settings

# ---------------------------------------------------------------------------
# Paths
# ---------------------------------------------------------------------------
BASE_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SESSION_DIR = os.path.join(BASE_DIR, "browser_session")


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

async def _random_delay(lo: float = 1.0, hi: float = 2.5) -> None:
    await asyncio.sleep(random.uniform(lo, hi))


async def _safe_text(page: Page, selector: str, default: str = "") -> str:
    try:
        el = await page.query_selector(selector)
        if el:
            return (await el.inner_text()).strip()
    except Exception:
        pass
    return default


def _is_logged_in_url(url: str) -> bool:
    login_paths = ["/login", "/signup", "/register"]
    return not any(p in url for p in login_paths)


# ---------------------------------------------------------------------------
# Public: create_persistent_context
# ---------------------------------------------------------------------------

async def create_persistent_context(playwright):
    """
    Launch (or re-open) a persistent Chromium context backed by SESSION_DIR.
    Returns (context, page).
    """
    os.makedirs(SESSION_DIR, exist_ok=True)
    context = await playwright.chromium.launch_persistent_context(
        SESSION_DIR,
        headless=False,
        viewport={"width": 1280, "height": 800},
        user_agent=(
            "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
            "AppleWebKit/537.36 (KHTML, like Gecko) "
            "Chrome/120.0.0.0 Safari/537.36"
        ),
        args=["--disable-blink-features=AutomationControlled"],
        ignore_default_args=["--enable-automation"],
    )
    pages = context.pages
    page = pages[0] if pages else await context.new_page()
    return context, page


# ---------------------------------------------------------------------------
# Public: login
# ---------------------------------------------------------------------------

async def login(page: Page) -> bool:
    """
    Check / establish Internshala session.
    First run: asks user to log in manually in the open browser.
    Subsequent runs: session is already saved — fully automatic.
    """
    print("[Scraper] Checking Internshala session ...")
    try:
        await page.goto(
            "https://internshala.com/student/dashboard",
            wait_until="domcontentloaded",
            timeout=30000,
        )
        await _random_delay(2.0, 3.0)
    except Exception as e:
        print(f"[Scraper] Navigation error: {e}")
        return False

    if _is_logged_in_url(page.url):
        print(f"[Scraper] Session active — logged in as {settings.INTERNSHALA_EMAIL}")
        return True

    # Need manual login
    print()
    print("=" * 60)
    print("  ACTION REQUIRED — Manual Login")
    print("=" * 60)
    print("  Internshala requires a CAPTCHA on the first run.")
    print("  Please:")
    print("    1. Look at the Chromium browser window.")
    print("    2. Log in with your Internshala credentials.")
    print(f"       Email   : {settings.INTERNSHALA_EMAIL}")
    print(f"       Password: {settings.INTERNSHALA_PASSWORD}")
    print("    3. After you see your dashboard, press ENTER here.")
    print("=" * 60)

    try:
        await page.goto("https://internshala.com/login/user", wait_until="domcontentloaded", timeout=15000)
    except Exception:
        pass

    input("\n  >>> Press ENTER after you have logged in ... ")
    print()

    for _ in range(30):
        if _is_logged_in_url(page.url):
            print("[Scraper] Login confirmed. Session saved.")
            return True
        await _random_delay(1.5, 2.5)
        try:
            await page.wait_for_load_state("domcontentloaded", timeout=5000)
        except Exception:
            pass

    if _is_logged_in_url(page.url):
        print("[Scraper] Login confirmed.")
        return True

    print("[Scraper] Login not detected. Check that you are fully logged in and retry.")
    return False


# ---------------------------------------------------------------------------
# Detail page — only called for final matched jobs
# ---------------------------------------------------------------------------

async def fetch_detail(page: Page, url: str) -> dict:
    """
    Load the listing detail page and return full description + company text.
    Only called for jobs that have already passed filter + scoring.
    """
    detail = {"job_description": "", "company_description": ""}
    try:
        await page.goto(url, wait_until="domcontentloaded", timeout=30000)
        await _random_delay(1.0, 2.0)

        # Job description — works for both internships and jobs
        for sel in [".internship_details", ".text-container", ".detail_view"]:
            try:
                el = await page.query_selector(sel)
                if el:
                    text = (await el.inner_text()).strip()
                    if len(text) > 50:
                        detail["job_description"] = text
                        break
            except Exception:
                pass

        # Company description
        for sel in [".about_company_text_container", ".about_company"]:
            try:
                el = await page.query_selector(sel)
                if el:
                    text = (await el.inner_text()).strip()
                    if len(text) > 20:
                        detail["company_description"] = text
                        break
            except Exception:
                pass

    except Exception as e:
        print(f"    [Detail] Failed to fetch {url}: {e}")
    return detail


# ---------------------------------------------------------------------------
# Parse a single card element from the search results page
# ---------------------------------------------------------------------------

async def _parse_card(card) -> Optional[dict]:
    """
    Extract all data from a single listing card.

    Key selectors (verified against live Internshala HTML March 2026):
      Title   : h2.job-internship-name a  /  a.job-title-href
      URL     : data-href attribute on .individual_internship OR a.job-title-href[href]
      Company : p.company-name
      Location: .locations a  (may say "Work from home")
      Salary  : span.stipend  (internship) | .row-1-item span.desktop (job annual)
      Snippet : .about_job .text  (short job description on card)
    """
    try:
        # ---- Title ----
        title = ""
        for sel in ["h2.job-internship-name a", "a.job-title-href", "h2 a", "h3 a"]:
            try:
                el = await card.query_selector(sel)
                if el:
                    title = (await el.inner_text()).strip()
                    if title:
                        break
            except Exception:
                pass

        # ---- Apply URL ----
        apply_url = ""
        # Prefer data-href attribute on the card container (always present)
        try:
            dh = await card.get_attribute("data-href")
            if dh:
                apply_url = dh if dh.startswith("http") else "https://internshala.com" + dh
        except Exception:
            pass
        # Fallback: href on title link
        if not apply_url:
            for sel in ["a.job-title-href", "h2.job-internship-name a", "h2 a"]:
                try:
                    el = await card.query_selector(sel)
                    if el:
                        href = await el.get_attribute("href") or ""
                        if href:
                            apply_url = href if href.startswith("http") else "https://internshala.com" + href
                            break
                except Exception:
                    pass

        if not title or not apply_url:
            return None

        # ---- Company ----
        company = ""
        for sel in ["p.company-name", ".company_name p", ".company-name", ".company_name a"]:
            try:
                el = await card.query_selector(sel)
                if el:
                    company = (await el.inner_text()).strip()
                    if company:
                        break
            except Exception:
                pass

        # ---- Location & Work Mode ----
        location = ""
        mode = "In office"
        for sel in [".locations a", ".locations span", ".location_link"]:
            try:
                els = await card.query_selector_all(sel)
                if els:
                    parts = [(await e.inner_text()).strip() for e in els]
                    location = ", ".join(p for p in parts if p)
                    break
            except Exception:
                pass

        loc_lower = location.lower()
        if "work from home" in loc_lower or "remote" in loc_lower or "wfh" in loc_lower:
            mode = "Work from home"

        # Also check badge elements for hybrid
        try:
            badges = await card.query_selector_all(".status-pill, .badge, [class*='hybrid']")
            for b in badges:
                t = (await b.inner_text()).strip().lower()
                if "hybrid" in t:
                    mode = "Hybrid"
                elif "remote" in t or "home" in t:
                    mode = "Work from home"
        except Exception:
            pass

        # ---- Salary / Stipend ----
        salary = ""
        for sel in ["span.stipend", ".row-1-item span.desktop", ".salary span",
                    "[class*='stipend']", "[class*='salary']"]:
            try:
                el = await card.query_selector(sel)
                if el:
                    salary = (await el.inner_text()).strip()
                    if salary and salary not in ("", " "):
                        break
            except Exception:
                pass

        # ---- Date posted ----
        date_posted = ""
        for sel in [".status-success", ".days-left", ".posted_on", "[class*='posted']",
                    "[class*='days']", ".ic-16-clock ~ span"]:
            try:
                el = await card.query_selector(sel)
                if el:
                    date_posted = (await el.inner_text()).strip()
                    if date_posted:
                        break
            except Exception:
                pass

        # ---- Job description snippet (on card) ----
        job_snippet = ""
        for sel in [".about_job .text", ".about_job", ".internship_other_details_container"]:
            try:
                el = await card.query_selector(sel)
                if el:
                    job_snippet = (await el.inner_text()).strip()
                    if job_snippet:
                        break
            except Exception:
                pass

        return {
            "title": title,
            "company": company,
            "location": location,
            "salary": salary,
            "mode": mode,
            "date_posted": date_posted,
            "apply_url": apply_url,
            "job_description": job_snippet,   # snippet from card — good enough for scoring
            "company_description": "",
            "platform": "Internshala",
        }

    except Exception as e:
        print(f"    [Card] Parse error: {e}")
        return None


# ---------------------------------------------------------------------------
# Scrape one keyword × job_type
# ---------------------------------------------------------------------------

async def _scrape_keyword(page: Page, keyword: str, job_type: str, seen_urls: set) -> list[dict]:
    """Scrape up to MAX_PAGES_PER_KEYWORD pages for a single keyword."""
    results = []
    keyword_slug = keyword.strip().lower().replace(" ", "-")

    if job_type == "internship":
        search_url = f"https://internshala.com/internships/keywords-{keyword_slug}"
    else:
        search_url = f"https://internshala.com/jobs/keywords-{keyword_slug}"

    print(f"  [Scraper] '{keyword}' ({job_type})")

    try:
        await page.goto(search_url, wait_until="domcontentloaded", timeout=30000)
        await _random_delay(2.0, 3.0)
    except Exception as e:
        print(f"    Failed to load: {e}")
        return results

    for page_num in range(1, settings.MAX_PAGES_PER_KEYWORD + 1):
        print(f"    Page {page_num} ...", end=" ", flush=True)

        # Cards: .individual_internship (used for both internships AND jobs on Internshala)
        cards = []
        for sel in [".individual_internship", ".job_listing_card"]:
            try:
                found = await page.query_selector_all(sel)
                if found:
                    cards = found
                    break
            except Exception:
                pass

        if not cards:
            print("no cards found.")
            break

        page_count = 0
        for card in cards:
            # Skip ad cards (they have no data-href with /internship/ or /job/)
            try:
                dh = await card.get_attribute("data-href") or ""
                if not dh or ("internship" not in dh and "job" not in dh):
                    continue
            except Exception:
                continue

            job = await _parse_card(card)
            if job and job["apply_url"] not in seen_urls:
                seen_urls.add(job["apply_url"])
                results.append(job)
                page_count += 1

        print(f"{page_count} new listings.")

        # Pagination
        if page_num < settings.MAX_PAGES_PER_KEYWORD:
            next_clicked = False
            for next_sel in [
                "a.next_page", "a[rel='next']",
                ".pagination .next a", "li.next a",
                f"a[href*='page-{page_num + 1}']",
            ]:
                try:
                    btn = await page.query_selector(next_sel)
                    if btn:
                        await btn.click()
                        await page.wait_for_load_state("domcontentloaded", timeout=20000)
                        await _random_delay(1.5, 2.5)
                        next_clicked = True
                        break
                except Exception:
                    pass
            if not next_clicked:
                break

    return results


# ---------------------------------------------------------------------------
# Public API: scrape_all
# ---------------------------------------------------------------------------

async def scrape_all(page: Page) -> list[dict]:
    """
    Scrape all keywords × job types.
    Returns deduplicated list of job dicts.
    Detail pages are NOT fetched here — that's done in main.py only for matched jobs.
    """
    seen_urls: set = set()
    all_jobs: list[dict] = []

    for job_type in settings.JOB_TYPES:
        for keyword in settings.SEARCH_KEYWORDS:
            try:
                jobs = await _scrape_keyword(page, keyword, job_type, seen_urls)
                all_jobs.extend(jobs)
            except Exception as e:
                print(f"  [Scraper] Error on '{keyword}' ({job_type}): {e}")
            await _random_delay(1.0, 2.0)

    print(f"\n[Scraper] Total unique listings scraped: {len(all_jobs)}")
    return all_jobs
