"""
main.py
Job Application Agent — Internshala
Run: python main.py
"""

import asyncio
import io
import json
import os
import random
import sys
from datetime import datetime

# Force UTF-8 output so box-drawing / tick chars work on Windows terminals
if sys.stdout.encoding and sys.stdout.encoding.lower() != "utf-8":
    sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8", errors="replace")
if sys.stderr.encoding and sys.stderr.encoding.lower() != "utf-8":
    sys.stderr = io.TextIOWrapper(sys.stderr.buffer, encoding="utf-8", errors="replace")

# ---------------------------------------------------------------------------
# Path bootstrap (so all sub-packages can import config)
# ---------------------------------------------------------------------------
BASE_DIR = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, BASE_DIR)

# ---------------------------------------------------------------------------
# Imports
# ---------------------------------------------------------------------------
import config.settings as settings
from resume.parser import parse_resume
from scrapers.internshala import (login as internshala_login, scrape_all,
                                   create_persistent_context, fetch_detail)
from filters.location import filter_by_location
from filters.salary import filter_by_salary
from filters.mode import filter_by_mode
from filters.date_posted import filter_by_date
from matcher.scorer import filter_and_score
from applicator.auto_apply import apply_to_job

from playwright.async_api import async_playwright

from docx import Document
from docx.shared import Pt, RGBColor, Inches
from docx.enum.text import WD_ALIGN_PARAGRAPH
import docx.oxml.ns as qn_ns


# ---------------------------------------------------------------------------
# Utility: ensure output dir exists
# ---------------------------------------------------------------------------
def ensure_output_dir() -> str:
    out = os.path.join(BASE_DIR, "output")
    os.makedirs(out, exist_ok=True)
    return out


# ---------------------------------------------------------------------------
# ASCII banner
# ---------------------------------------------------------------------------
BANNER = r"""
╔══════════════════════════════════════════════════════════╗
║                                                          ║
║        JOB APPLICATION AGENT  ·  Internshala             ║
║                                                          ║
╚══════════════════════════════════════════════════════════╝
"""


# ---------------------------------------------------------------------------
# Print helpers
# ---------------------------------------------------------------------------

def _print_table(jobs: list[dict]) -> None:
    """Print a formatted table of matched jobs."""
    col_w = [40, 28, 7, 20, 18]
    headers = ["Title", "Company", "Score", "Location", "Salary"]
    sep = "  ".join("-" * w for w in col_w)

    def row_str(cells):
        return "  ".join(str(c)[:w].ljust(w) for c, w in zip(cells, col_w))

    print("\n" + row_str(headers))
    print(sep)
    for job in jobs:
        print(row_str([
            job.get("title", ""),
            job.get("company", ""),
            f"{job.get('score', 0)}/100",
            job.get("location", "")[:20],
            job.get("salary", "N/A")[:18],
        ]))
    print()


# ---------------------------------------------------------------------------
# DOCX report generation
# ---------------------------------------------------------------------------

def _add_horizontal_rule(doc: Document) -> None:
    from docx.oxml import OxmlElement
    p = doc.add_paragraph()
    pPr = p._p.get_or_add_pPr()
    pBdr = OxmlElement("w:pBdr")
    bottom = OxmlElement("w:bottom")
    bottom.set(qn_ns.qn("w:val"), "single")
    bottom.set(qn_ns.qn("w:sz"), "6")
    bottom.set(qn_ns.qn("w:space"), "1")
    bottom.set(qn_ns.qn("w:color"), "999999")
    pBdr.append(bottom)
    pPr.append(pBdr)


def generate_report(
    resume: dict,
    results: list[dict],
    stats: dict,
    out_dir: str,
) -> str:
    """
    Build a .docx report and return the file path.
    """
    now = datetime.now()
    date_str = now.strftime("%Y-%m-%d")
    filename = f"applied_jobs_{date_str}.docx"
    filepath = os.path.join(out_dir, filename)

    doc = Document()

    # ---- Title ----
    title_para = doc.add_heading(f"Job Applications Report — {date_str}", level=0)
    title_para.alignment = WD_ALIGN_PARAGRAPH.CENTER

    # ---- Meta ----
    doc.add_paragraph(f"Candidate: {resume.get('name', 'Unknown')}")
    doc.add_paragraph(f"Generated: {now.strftime('%Y-%m-%d %H:%M:%S')}")
    doc.add_paragraph()

    # ---- Summary table ----
    doc.add_heading("Summary", level=1)
    tbl = doc.add_table(rows=1, cols=2)
    tbl.style = "Table Grid"
    hdr = tbl.rows[0].cells
    hdr[0].text = "Metric"
    hdr[1].text = "Count"

    rows_data = [
        ("Total scraped", stats.get("total_scraped", 0)),
        ("Passed filters", stats.get("passed_filters", 0)),
        ("Matched (score ≥ threshold)", stats.get("matched", 0)),
        ("Applications submitted", stats.get("applied", 0)),
        ("Failed applications", stats.get("failed", 0)),
        ("Already applied (skipped)", stats.get("already_applied", 0)),
    ]
    for label, val in rows_data:
        row = tbl.add_row().cells
        row[0].text = label
        row[1].text = str(val)

    doc.add_paragraph()

    # ---- Per-job details ----
    doc.add_heading("Application Details", level=1)

    for res in results:
        job = res.get("job", {})
        status = res.get("status", "failed")

        # Heading: title @ company
        title_text = f"{job.get('title', 'Unknown')} @ {job.get('company', 'Unknown')}"
        heading = doc.add_heading(title_text, level=2)

        # URL as a hyperlink paragraph
        url = job.get("apply_url", "")
        if url:
            p = doc.add_paragraph()
            run = p.add_run(url)
            run.font.color.rgb = RGBColor(0x00, 0x56, 0xD2)
            run.font.underline = True

        # Quick-info grid
        info_lines = [
            f"Location   : {job.get('location', 'N/A')}",
            f"Work Mode  : {job.get('mode', 'N/A')}",
            f"Salary     : {job.get('salary', 'N/A')}",
            f"Date Posted: {job.get('date_posted', 'N/A')}",
            f"Match Score: {job.get('score', 0)}/100",
        ]
        for line in info_lines:
            doc.add_paragraph(line, style="List Bullet")

        # Company description
        if job.get("company_description"):
            doc.add_heading("About the Company", level=3)
            doc.add_paragraph(job["company_description"])

        # Job description
        if job.get("job_description"):
            doc.add_heading("Job Description", level=3)
            doc.add_paragraph(job["job_description"])

        # Cover letter sent
        if job.get("cover_letter"):
            doc.add_heading("Cover Letter Sent", level=3)
            doc.add_paragraph(job["cover_letter"])

        # Status
        status_label = "Applied ✓" if status == "success" else \
                       "Already Applied ✓" if status == "already_applied" else \
                       "Failed ✗"
        p_status = doc.add_paragraph()
        run = p_status.add_run(f"Status: {status_label}")
        run.bold = True
        if "✓" in status_label:
            run.font.color.rgb = RGBColor(0x00, 0x80, 0x00)
        else:
            run.font.color.rgb = RGBColor(0xCC, 0x00, 0x00)

        _add_horizontal_rule(doc)

    doc.save(filepath)
    return filepath


# ---------------------------------------------------------------------------
# Main async orchestration
# ---------------------------------------------------------------------------

async def main() -> None:
    print(BANNER)
    print(f"  Started: {datetime.now().strftime('%Y-%m-%d  %H:%M:%S')}\n")

    ensure_output_dir()

    # ------------------------------------------------------------------
    # 1. Parse resume
    # ------------------------------------------------------------------
    resume_path = os.path.join(BASE_DIR, "resume", "my_resume.pdf")
    try:
        print("=" * 60)
        print("STEP 1 — Parsing resume")
        print("=" * 60)
        resume = parse_resume(resume_path)
    except FileNotFoundError as e:
        print(f"\n[ERROR] {e}")
        sys.exit(1)

    # ------------------------------------------------------------------
    # 2. Launch Playwright + login
    # ------------------------------------------------------------------
    print("\n" + "=" * 60)
    print("STEP 2 — Launching browser & logging in to Internshala")
    print("=" * 60)

    async with async_playwright() as pw:
        # Persistent context keeps the session alive between runs.
        # First run → user logs in manually once. Every run after → fully automatic.
        context, page = await create_persistent_context(pw)

        logged_in = await internshala_login(page)
        if not logged_in:
            print("\n[ERROR] Login failed. Check credentials in config/settings.py")
            await context.close()
            sys.exit(1)

        # ------------------------------------------------------------------
        # 3. Scrape
        # ------------------------------------------------------------------
        print("\n" + "=" * 60)
        print("STEP 3 — Scraping listings")
        print("=" * 60)
        all_jobs = await scrape_all(page)
        total_scraped = len(all_jobs)

        # Blacklist filter
        if settings.BLACKLISTED_COMPANIES:
            bl = [c.lower() for c in settings.BLACKLISTED_COMPANIES]
            all_jobs = [
                j for j in all_jobs
                if not any(b in (j.get("company") or "").lower() for b in bl)
            ]
            print(f"[Filter] After blacklist: {len(all_jobs)} listings")

        # ------------------------------------------------------------------
        # 4. Apply filters
        # ------------------------------------------------------------------
        print("\n" + "=" * 60)
        print("STEP 4 — Applying filters")
        print("=" * 60)

        jobs = filter_by_location(all_jobs)
        print(f"  After location filter  : {len(jobs)} listings")

        jobs = filter_by_salary(jobs)
        print(f"  After salary filter    : {len(jobs)} listings")

        jobs = filter_by_mode(jobs)
        print(f"  After mode filter      : {len(jobs)} listings")

        jobs = filter_by_date(jobs)
        print(f"  After date filter      : {len(jobs)} listings")

        passed_filters = len(jobs)

        # ------------------------------------------------------------------
        # 5. Score & match
        # ------------------------------------------------------------------
        print("\n" + "=" * 60)
        print(f"STEP 5 — Scoring jobs (threshold: {settings.MIN_SCORE}/100)")
        print("=" * 60)

        matched_jobs = filter_and_score(resume, jobs)
        print(f"  Jobs above score threshold: {len(matched_jobs)}")

        if not matched_jobs:
            print("\n[INFO] No matching jobs found. Try lowering MIN_SCORE or adjusting filters.")
            await context.close()
            sys.exit(0)

        # ------------------------------------------------------------------
        # 5b. Fetch full detail pages for matched jobs only
        # ------------------------------------------------------------------
        cap_pre = min(len(matched_jobs), settings.MAX_APPLY_PER_RUN)
        print(f"\n[Scraper] Fetching detail pages for top {cap_pre} matched jobs ...")
        for i, job in enumerate(matched_jobs[:cap_pre]):
            print(f"  [{i+1}/{cap_pre}] {job['title']} @ {job['company']} ...", end=" ", flush=True)
            try:
                detail = await fetch_detail(page, job["apply_url"])
                # Merge detail into the job (overwrite snippet with full description)
                if detail.get("job_description"):
                    job["job_description"] = detail["job_description"]
                if detail.get("company_description"):
                    job["company_description"] = detail["company_description"]
                print("ok")
            except Exception as e:
                print(f"skip ({e})")
            await asyncio.sleep(random.uniform(1.0, 2.0))

        # ------------------------------------------------------------------
        # 6. Display table
        # ------------------------------------------------------------------
        print("\n" + "=" * 60)
        print("STEP 6 — Matched jobs")
        print("=" * 60)
        _print_table(matched_jobs)

        # ------------------------------------------------------------------
        # 7. Ask user
        # ------------------------------------------------------------------
        cap = min(len(matched_jobs), settings.MAX_APPLY_PER_RUN)
        answer = input(f"Found {len(matched_jobs)} matching jobs. Apply to top {cap}? (y/n): ").strip().lower()
        if answer != "y":
            print("Cancelled. No applications submitted.")
            await context.close()
            sys.exit(0)

        # ------------------------------------------------------------------
        # 8. Apply
        # ------------------------------------------------------------------
        print("\n" + "=" * 60)
        print("STEP 7 — Applying to jobs")
        print("=" * 60)

        results: list[dict] = []
        n_success = 0
        n_failed = 0
        n_already = 0

        for i, job in enumerate(matched_jobs[:cap]):
            print(
                f"\n  [{i+1}/{cap}] {job.get('title')} @ {job.get('company')}"
                f"  (score: {job.get('score')}/100)"
            )
            res = await apply_to_job(page, job, resume)
            results.append(res)

            if res["status"] == "success":
                n_success += 1
                print(f"    → Applied ✓")
            elif res["status"] == "already_applied":
                n_already += 1
                print(f"    → Already applied (skipped)")
            else:
                n_failed += 1
                print(f"    → Failed ✗")

        # ------------------------------------------------------------------
        # 9. Generate report
        # ------------------------------------------------------------------
        print("\n" + "=" * 60)
        print("STEP 8 — Generating report")
        print("=" * 60)

        stats = {
            "total_scraped": total_scraped,
            "passed_filters": passed_filters,
            "matched": len(matched_jobs),
            "applied": n_success,
            "failed": n_failed,
            "already_applied": n_already,
        }

        out_dir = ensure_output_dir()
        report_path = generate_report(resume, results, stats, out_dir)

        # ------------------------------------------------------------------
        # 10. Final summary
        # ------------------------------------------------------------------
        print("\n" + "=" * 60)
        print("FINAL SUMMARY")
        print("=" * 60)
        print(f"  Total scraped          : {total_scraped}")
        print(f"  Passed all filters     : {passed_filters}")
        print(f"  Matched (≥{settings.MIN_SCORE} score)  : {len(matched_jobs)}")
        print(f"  Applied successfully   : {n_success}")
        print(f"  Failed                 : {n_failed}")
        print(f"  Already applied (skip) : {n_already}")
        print(f"\n  Report saved to: {report_path}")

        await context.close()
        print("\n[Done] Browser closed. Goodbye!\n")


# ---------------------------------------------------------------------------
# Entry point
# ---------------------------------------------------------------------------
if __name__ == "__main__":
    asyncio.run(main())
