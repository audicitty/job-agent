"""
applicator/auto_apply.py
Automates the Internshala application flow using Playwright.
Robust version: handles modals, multi-step forms, external redirects,
and provides detailed debug output on each step.
"""

import asyncio
import json
import os
import random
from datetime import datetime
from playwright.async_api import Page, TimeoutError as PWTimeout

import sys
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import config.settings as settings
from applicator.message_template import generate_cover_letter


# ---------------------------------------------------------------------------
# Applied log helpers
# ---------------------------------------------------------------------------

def _get_log_path() -> str:
    base_dir = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    return os.path.join(base_dir, "output", "applied_log.json")


def _load_applied_urls() -> set:
    path = _get_log_path()
    if not os.path.exists(path):
        return set()
    try:
        with open(path, "r", encoding="utf-8") as f:
            data = json.load(f)
        return set(data)
    except Exception:
        return set()


def _save_applied_url(url: str) -> None:
    path = _get_log_path()
    existing = _load_applied_urls()
    existing.add(url)
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8") as f:
        json.dump(list(existing), f, indent=2)


# ---------------------------------------------------------------------------
# Resume path
# ---------------------------------------------------------------------------

def _resume_path() -> str:
    base_dir = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    return os.path.join(base_dir, "resume", "my_resume.pdf")


# ---------------------------------------------------------------------------
# Low-level helpers
# ---------------------------------------------------------------------------

async def _random_delay(lo: float = 3.0, hi: float = 7.0) -> None:
    await asyncio.sleep(random.uniform(lo, hi))


async def _wait_and_click(page: Page, selectors: list, timeout: int = 6000,
                           label: str = "button") -> bool:
    """
    Try each selector in turn; click the first visible one found.
    Returns True on success.
    """
    for sel in selectors:
        try:
            el = await page.wait_for_selector(sel, timeout=timeout, state="visible")
            if el:
                await el.scroll_into_view_if_needed()
                await el.click()
                return True
        except Exception:
            pass
    return False


async def _wait_and_fill(page: Page, selectors: list, value: str,
                          timeout: int = 4000) -> bool:
    """
    Try each selector in turn; fill the first visible input/textarea.
    Returns True on success.
    """
    for sel in selectors:
        try:
            el = await page.wait_for_selector(sel, timeout=timeout, state="visible")
            if el:
                await el.scroll_into_view_if_needed()
                await el.click()
                await el.fill(value)
                return True
        except Exception:
            pass
    return False


async def _debug_buttons(page: Page) -> None:
    """Print all visible buttons/inputs on the page to aid debugging."""
    try:
        info = await page.evaluate("""() => {
            const els = document.querySelectorAll('button, input[type=submit], a.btn, [role=button]');
            return Array.from(els).map(el => ({
                tag: el.tagName,
                id: el.id || '',
                cls: (el.className || '').slice(0, 60),
                text: (el.innerText || el.value || '').trim().slice(0, 60),
                visible: el.offsetParent !== null
            })).filter(e => e.visible).slice(0, 20);
        }""")
        print("    [Debug] Visible buttons on page:")
        for b in info:
            print(f"      <{b['tag']}> id='{b['id']}' text='{b['text']}' cls='{b['cls']}'")
    except Exception:
        pass


async def _debug_inputs(page: Page) -> None:
    """Print all visible input/textarea fields."""
    try:
        info = await page.evaluate("""() => {
            const els = document.querySelectorAll('input, textarea, select');
            return Array.from(els).map(el => ({
                tag: el.tagName,
                type: el.type || '',
                id: el.id || '',
                name: el.name || '',
                placeholder: (el.placeholder || '').slice(0, 60),
                visible: el.offsetParent !== null
            })).filter(e => e.visible).slice(0, 20);
        }""")
        print("    [Debug] Visible inputs on page:")
        for i in info:
            print(f"      <{i['tag']} type={i['type']}> id='{i['id']}' name='{i['name']}' placeholder='{i['placeholder']}'")
    except Exception:
        pass


# ---------------------------------------------------------------------------
# Modal detection
# ---------------------------------------------------------------------------

MODAL_SELECTORS = [
    "#application_form_modal",
    "#easy_apply_modal",
    "#apply_modal",
    "#applicationModal",
    ".application-form-modal",
    ".modal.show",
    ".modal.fade.show",
    ".modal-dialog:visible",
    "[id*='apply'][class*='modal']",
    "[class*='apply'][class*='modal']",
    "[role='dialog']:visible",
]

async def _wait_for_modal(page: Page, timeout: int = 10000) -> bool:
    """Wait until any known application modal becomes visible."""
    deadline = asyncio.get_event_loop().time() + timeout / 1000
    while asyncio.get_event_loop().time() < deadline:
        for sel in MODAL_SELECTORS:
            try:
                el = await page.query_selector(sel)
                if el and await el.is_visible():
                    return True
            except Exception:
                pass
        # Also check if page URL changed to an application page
        if "/apply" in page.url or "application" in page.url:
            return True
        # JS fallback: any visible modal-like overlay
        try:
            found = await page.evaluate("""() => {
                const candidates = document.querySelectorAll(
                    '.modal, [role="dialog"], .overlay, [class*="modal"], [id*="modal"]'
                );
                return Array.from(candidates).some(el => {
                    const st = window.getComputedStyle(el);
                    return st.display !== 'none' && st.visibility !== 'hidden'
                           && el.offsetParent !== null;
                });
            }""")
            if found:
                return True
        except Exception:
            pass
        await asyncio.sleep(0.5)
    return False


# ---------------------------------------------------------------------------
# Apply Now button detection
# ---------------------------------------------------------------------------

APPLY_BTN_SELECTORS = [
    # Internshala internship page
    "a#apply_now_button",
    "button#apply_now_button",
    "#apply_now_button",
    # Generic text matches
    "a.apply_now_button",
    ".apply_now_button",
    "a[id*='apply_now']",
    "button[id*='apply_now']",
    # Fallback text-based
    "button:has-text('Apply Now')",
    "a:has-text('Apply Now')",
    "button:has-text('Apply')",
    # Internshala jobs page
    "a.btn-primary:has-text('Apply')",
    ".apply-btn",
    "#apply-button",
    "a[href*='apply']:visible",
]


# ---------------------------------------------------------------------------
# Cover-letter / form field selectors
# ---------------------------------------------------------------------------

COVER_LETTER_SELECTORS = [
    "textarea#cover_letter",
    "textarea[name='cover_letter']",
    "textarea.cover-letter",
    "textarea#message",
    "textarea[name='message']",
    "textarea[placeholder*='cover']",
    "textarea[placeholder*='Cover']",
    "textarea[placeholder*='write']",
    "textarea[placeholder*='message']",
    "textarea[placeholder*='letter']",
    "textarea",          # last resort: first visible textarea
]

AVAILABILITY_SELECTORS = [
    "input#availability",
    "input[name='availability']",
    "input[placeholder*='vailability']",
    "input[placeholder*='join']",
    "input[placeholder*='notice']",
    "input[placeholder*='start']",
]

STIPEND_SELECTORS = [
    "input#expected_stipend",
    "input[name='expected_stipend']",
    "input[placeholder*='stipend']",
    "input[placeholder*='Stipend']",
    "input[placeholder*='salary']",
    "input[placeholder*='Salary']",
    "input[placeholder*='expected']",
    "input[placeholder*='Expected']",
    "input[placeholder*='CTC']",
]

# Submit / Continue / Next selectors — ordered by specificity
SUBMIT_SELECTORS = [
    # Internshala specific
    "button#submit",
    "button#submit_application",
    "input#submit",
    "#submit_button",
    "#submitApplication",
    # Text based (most common)
    "button:has-text('Submit Application')",
    "button:has-text('Submit application')",
    "button:has-text('Submit')",
    "button:has-text('Send Application')",
    "button:has-text('Apply')",
    "button:has-text('Continue')",
    "button:has-text('Next')",
    # Generic
    "button[type='submit']",
    "input[type='submit']",
    # Modal footer buttons
    ".modal-footer button",
    ".modal-footer input[type='submit']",
    ".btn-primary[type='submit']",
    ".btn-success[type='submit']",
    # Any primary/success button inside a modal
    ".modal.show .btn-primary",
    ".modal.show .btn-success",
    "[role='dialog'] button[type='submit']",
    "[role='dialog'] .btn-primary",
]


# ---------------------------------------------------------------------------
# Core per-job application logic
# ---------------------------------------------------------------------------

async def _fill_application_form(page: Page, cover_letter: str) -> bool:
    """
    Fill in the application form fields that are visible.
    Returns True if at least the cover letter was filled (or no textarea found).
    """
    # --- Cover letter ---
    cl_filled = await _wait_and_fill(page, COVER_LETTER_SELECTORS, cover_letter)
    if cl_filled:
        print("    [Apply] ✓ Cover letter filled")
    else:
        print("    [Apply] ⚠ Cover letter field not found (may not be required)")

    await asyncio.sleep(0.5)

    # --- Availability ---
    av_filled = await _wait_and_fill(page, AVAILABILITY_SELECTORS, "Immediately",
                                      timeout=2000)
    if av_filled:
        print("    [Apply] ✓ Availability filled")

    # --- Expected stipend / salary ---
    st_filled = await _wait_and_fill(page, STIPEND_SELECTORS,
                                      str(settings.MIN_SALARY), timeout=2000)
    if st_filled:
        print("    [Apply] ✓ Expected stipend filled")

    # --- Resume upload ---
    resume_path = _resume_path()
    if os.path.exists(resume_path):
        for file_sel in [
            "input[type='file']",
            "input[name='resume']",
            "input#resume",
            "input[accept='.pdf']",
            "input[accept='application/pdf,.doc,.docx']",
            "input[accept*='pdf']",
        ]:
            try:
                file_input = await page.query_selector(file_sel)
                if file_input:
                    await file_input.set_input_files(resume_path)
                    print("    [Apply] ✓ Resume attached")
                    await asyncio.sleep(1)
                    break
            except Exception:
                pass

    return True


async def _click_submit(page: Page) -> bool:
    """
    Try to click the final Submit/Continue button.
    Handles multi-step modals by clicking Continue first, then Submit.
    """
    # Step A: If a Continue/Next button is present, click it first (multi-step form)
    continue_selectors = [
        ".modal.show button:has-text('Continue')",
        "[role='dialog'] button:has-text('Continue')",
        "button:has-text('Continue')",
        "button:has-text('Next')",
        "button:has-text('Proceed')",
    ]
    continued = await _wait_and_click(page, continue_selectors,
                                       timeout=3000, label="Continue")
    if continued:
        print("    [Apply] ✓ Clicked Continue (multi-step)")
        await asyncio.sleep(2)
        # Fill availability / stipend on the new step if they appear
        await _wait_and_fill(page, AVAILABILITY_SELECTORS, "Immediately", timeout=2000)
        await _wait_and_fill(page, STIPEND_SELECTORS, str(settings.MIN_SALARY), timeout=2000)

    # Step B: Click the final Submit
    submitted = await _wait_and_click(page, SUBMIT_SELECTORS,
                                       timeout=8000, label="Submit")
    return submitted


# ---------------------------------------------------------------------------
# Public API
# ---------------------------------------------------------------------------

async def apply_to_job(page: Page, job: dict, resume: dict) -> dict:
    """
    Attempt to apply to a single job on Internshala.

    Returns a result dict:
      {
        "status": "success" | "failed" | "already_applied" | "skipped",
        "job": <job dict with 'cover_letter' key added>,
        "timestamp": ISO timestamp
      }
    """
    url = job.get("apply_url", "")
    result = {
        "status": "failed",
        "job": job,
        "timestamp": datetime.now().isoformat(),
    }

    if not url:
        return result

    # ── Already applied? ──────────────────────────────────────────────────
    applied_urls = _load_applied_urls()
    if url in applied_urls:
        result["status"] = "already_applied"
        return result

    # ── Generate cover letter ─────────────────────────────────────────────
    top_skills = resume.get("skills", [])[:3]
    cover_letter = generate_cover_letter(
        candidate_name=resume.get("name", "Candidate"),
        top_skills=top_skills,
        company_name=job.get("company", "your company"),
        job_title=job.get("title", "this role"),
    )
    job["cover_letter"] = cover_letter

    try:
        # ── Navigate to listing ───────────────────────────────────────────
        await page.goto(url, wait_until="domcontentloaded", timeout=30000)
        await asyncio.sleep(3)   # let JS render fully

        # Guard: did we land on Internshala at all?
        if "internshala.com" not in page.url:
            print(f"    [Apply] Redirected off-site → skipping")
            result["status"] = "failed"
            return result

        # Guard: external application
        ext_signals = await page.evaluate("""() => {
            const text = document.body.innerText || '';
            return text.includes('Apply on Company Website') ||
                   text.includes('Apply on company website') ||
                   text.includes('Visit company website to apply');
        }""")
        if ext_signals:
            print(f"    [Apply] External application (company website) → skipping")
            result["status"] = "skipped"
            return result

        # Guard: already applied badge
        already = await page.evaluate("""() => {
            const text = document.body.innerText || '';
            return text.includes('Already Applied') ||
                   text.includes('You have applied') ||
                   text.includes('Application Submitted');
        }""")
        if already:
            result["status"] = "already_applied"
            _save_applied_url(url)
            return result

        # ── Click Apply Now ───────────────────────────────────────────────
        apply_clicked = await _wait_and_click(page, APPLY_BTN_SELECTORS,
                                               timeout=8000, label="Apply Now")
        if not apply_clicked:
            print(f"    [Apply] ✗ Apply Now button not found — dumping visible buttons:")
            await _debug_buttons(page)
            result["status"] = "failed"
            return result

        print(f"    [Apply] ✓ Clicked Apply Now")
        await asyncio.sleep(2)

        # ── Wait for modal / application page ────────────────────────────
        modal_appeared = await _wait_for_modal(page, timeout=10000)
        if not modal_appeared:
            # Maybe the page navigated to a new URL (full-page form)
            await asyncio.sleep(2)
            # Check if we're now on an application page
            if "/apply" not in page.url and "application" not in page.url:
                print(f"    [Apply] ✗ Application modal did not appear — dumping page:")
                await _debug_buttons(page)
                await _debug_inputs(page)
                result["status"] = "failed"
                return result

        print(f"    [Apply] ✓ Application form detected")

        # ── Fill the form ────────────────────────────────────────────────
        await _fill_application_form(page, cover_letter)
        await asyncio.sleep(1)

        # ── Click Submit ─────────────────────────────────────────────────
        submitted = await _click_submit(page)

        if not submitted:
            print(f"    [Apply] ✗ Submit button not found — dumping visible buttons:")
            await _debug_buttons(page)
            result["status"] = "failed"
            return result

        print(f"    [Apply] ✓ Clicked Submit")
        await asyncio.sleep(3)

        # ── Verify success ────────────────────────────────────────────────
        page_text = (await page.content()).lower()

        already_signals = ["already applied", "you have already"]
        success_signals = [
            "application submitted", "applied successfully",
            "you have applied", "thank you for applying",
            "successfully applied", "application received",
            "your application", "we'll notify",
        ]

        if any(s in page_text for s in already_signals):
            result["status"] = "already_applied"
            _save_applied_url(url)
        elif any(s in page_text for s in success_signals):
            result["status"] = "success"
            _save_applied_url(url)
        else:
            # No confirmation text but we got through — count as success
            result["status"] = "success"
            _save_applied_url(url)

    except PWTimeout as te:
        print(f"    [Apply] ✗ Timeout: {te}")
        result["status"] = "failed"
    except Exception as e:
        print(f"    [Apply] ✗ Exception: {e}")
        result["status"] = "failed"
    finally:
        await _random_delay(3.0, 7.0)

    return result
