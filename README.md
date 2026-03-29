# Job Application Agent — Internshala

Automatically scrapes, filters, scores, and applies to internships and jobs on
Internshala — all from your laptop, 100% free, no paid APIs.

---

## SETUP (first time only)

### 1. Install Python dependencies

```bash
pip install -r requirements.txt
```

### 2. Install Chromium browser for Playwright

```bash
playwright install chromium
```

### 3. Add your resume

Drop your resume PDF here (must be this exact path):

```
resume/my_resume.pdf
```

### 4. Configure your preferences

Open `config/settings.py` and fill in:

| Setting | What to fill |
|---|---|
| `INTERNSHALA_EMAIL` | Your Internshala login email |
| `INTERNSHALA_PASSWORD` | Your Internshala password |
| `SEARCH_KEYWORDS` | List of job titles to search |
| `LOCATIONS` | Cities you want to work in |
| `WORK_MODES` | Acceptable work modes |
| `MIN_SALARY` / `MAX_SALARY` | Monthly stipend/salary range (INR) |
| `DATE_FILTER` | `"24h"`, `"3d"`, `"1w"`, or `"1m"` |
| `JOB_TYPES` | `["internship"]`, `["job"]`, or both |
| `MIN_SCORE` | Minimum match score 0–100 (default 60) |
| `MAX_APPLY_PER_RUN` | Cap on applications per run |
| `BLACKLISTED_COMPANIES` | Companies to skip |

---

## RUN

```bash
python main.py
```

A real Chromium browser window will open — you can watch every step live.

The agent will:
1. Parse your resume
2. Log in to Internshala
3. Scrape listings for every keyword
4. Apply location / salary / mode / date filters
5. Score each job against your resume (TF-IDF)
6. Show you a table of the best matches
7. Ask `Found X jobs. Apply to all? (y/n):`
8. Auto-fill and submit each application
9. Save a `.docx` report in the `output/` folder

---

## OUTPUT

| File | Description |
|---|---|
| `output/applied_jobs_YYYY-MM-DD.docx` | Full report with every application |
| `output/applied_log.json` | URLs already applied to (never applied twice) |

---

## FOLDER STRUCTURE

```
job-agent/
├── main.py                  ← Run this
├── requirements.txt
├── README.md
├── config/
│   └── settings.py          ← Your preferences go here
├── resume/
│   ├── parser.py
│   └── my_resume.pdf        ← Drop your resume here
├── scrapers/
│   └── internshala.py
├── filters/
│   ├── location.py
│   ├── salary.py
│   ├── mode.py
│   └── date_posted.py
├── matcher/
│   └── scorer.py
├── applicator/
│   ├── auto_apply.py
│   └── message_template.py
└── output/
    └── applied_log.json     ← Auto-created on first run
```

---

## NOTES

- **Never applied twice**: the agent checks `output/applied_log.json` before every application.
- **Headful browser**: the Chromium window stays open so you can watch and intervene if needed.
- **No paid APIs**: scoring uses scikit-learn TF-IDF; cover letters use Python string formatting.
- **Windows & Mac compatible**: all paths use `os.path` for cross-platform support.
