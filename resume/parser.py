"""
resume/parser.py
Extracts structured data from resume/my_resume.pdf using pdfplumber.
"""

import re
import os
import pdfplumber

# ---------------------------------------------------------------------------
# Built-in tech-skill vocabulary (150+ terms)
# ---------------------------------------------------------------------------
KNOWN_SKILLS = [
    # Languages
    "Python", "JavaScript", "TypeScript", "Java", "C++", "C", "C#", "Go",
    "Rust", "PHP", "Ruby", "Swift", "Kotlin", "Scala", "R", "MATLAB",
    "Perl", "Haskell", "Elixir", "Dart",
    # Web – frontend
    "HTML", "CSS", "React", "React Native", "Next.js", "Vue.js", "Angular",
    "Svelte", "jQuery", "Bootstrap", "Tailwind CSS", "Material UI",
    "Chakra UI", "Sass", "SCSS", "Webpack", "Vite", "Babel",
    # Web – backend
    "Node.js", "Express", "Django", "Flask", "FastAPI", "Spring Boot",
    "Laravel", "Rails", "ASP.NET", "Hapi.js", "Koa.js", "NestJS",
    # Databases
    "SQL", "PostgreSQL", "MySQL", "SQLite", "MongoDB", "Redis",
    "Elasticsearch", "Cassandra", "DynamoDB", "Firebase", "Supabase",
    "Prisma", "SQLAlchemy", "Sequelize", "Mongoose",
    # Cloud & DevOps
    "AWS", "GCP", "Azure", "Docker", "Kubernetes", "Terraform", "Ansible",
    "Jenkins", "GitHub Actions", "CircleCI", "Travis CI", "CI/CD",
    "Nginx", "Apache", "Linux", "Bash", "Shell",
    # Data & ML / AI
    "TensorFlow", "PyTorch", "Keras", "scikit-learn", "Pandas", "NumPy",
    "Matplotlib", "Seaborn", "Plotly", "OpenCV", "NLTK", "SpaCy",
    "Hugging Face", "LangChain", "LlamaIndex", "RAG", "LLM", "NLP",
    "Computer Vision", "Deep Learning", "Machine Learning",
    "Data Science", "Data Analysis", "Feature Engineering",
    "XGBoost", "LightGBM", "CatBoost",
    # APIs & messaging
    "REST API", "GraphQL", "gRPC", "WebSockets", "Kafka", "RabbitMQ",
    "Celery", "Socket.io",
    # Testing & tooling
    "Selenium", "Playwright", "Cypress", "Jest", "Pytest", "Mocha",
    "Postman", "Swagger", "OpenAPI",
    # Version control & project
    "Git", "GitHub", "GitLab", "Bitbucket", "Jira", "Confluence",
    "Figma", "Notion",
    # Mobile
    "Flutter", "React Native", "Android", "iOS", "Expo",
    # Misc
    "Microservices", "Serverless", "OAuth", "JWT", "WebRTC",
    "Blockchain", "Solidity", "Web3.js",
]

# lowercase lookup for fast matching
_SKILLS_LOWER = {s.lower(): s for s in KNOWN_SKILLS}


def _extract_text(pdf_path: str) -> str:
    """Return all text from the PDF as a single clean string."""
    pages_text = []
    with pdfplumber.open(pdf_path) as pdf:
        for page in pdf.pages:
            text = page.extract_text()
            if text:
                pages_text.append(text)
    return "\n".join(pages_text)


def _extract_name(lines: list[str]) -> str:
    """
    Heuristic: look for a line that says 'Name: ...' first,
    then fall back to the first non-empty line that looks like a name
    (≤5 words, no digits, no special chars).
    """
    for line in lines:
        m = re.match(r"(?i)name\s*[:\-]\s*(.+)", line.strip())
        if m:
            return m.group(1).strip()

    for line in lines:
        stripped = line.strip()
        if not stripped:
            continue
        words = stripped.split()
        if 1 <= len(words) <= 5 and not re.search(r"[0-9@|/\\]", stripped):
            return stripped
    return "Unknown"


def _extract_skills(text: str) -> list[str]:
    """Find every known skill that appears in the resume text (case-insensitive)."""
    found = []
    text_lower = text.lower()
    for skill_lower, skill_original in _SKILLS_LOWER.items():
        # word-boundary match so "C" doesn't match "CI/CD" etc.
        pattern = r"(?<![a-z0-9])" + re.escape(skill_lower) + r"(?![a-z0-9])"
        if re.search(pattern, text_lower):
            found.append(skill_original)
    return found


def _extract_experience(text: str) -> int:
    """
    Look for patterns like:
      '2 years', '2+ years', '2.5 years', '2 years of experience'
    Returns the highest number found, or 0.
    """
    patterns = [
        r"(\d+(?:\.\d+)?)\+?\s*years?\s+(?:of\s+)?(?:experience|exp)",
        r"experience\s+of\s+(\d+(?:\.\d+)?)\+?\s*years?",
        r"(\d+(?:\.\d+)?)\+?\s*years?",
    ]
    max_exp = 0
    for pat in patterns:
        for m in re.finditer(pat, text, re.IGNORECASE):
            try:
                val = float(m.group(1))
                max_exp = max(max_exp, val)
            except ValueError:
                pass
    return int(max_exp)


def _extract_education(text: str) -> str:
    """
    Grab the first line that contains a degree keyword.
    Falls back to a line containing "university" / "college" / "institute".
    """
    degree_keywords = [
        "b.tech", "b.e.", "b.sc", "b.com", "bca", "mca", "m.tech",
        "m.sc", "mba", "bachelor", "master", "phd", "diploma",
        "b tech", "m tech", "b.e", "be ", "me ",
    ]
    college_keywords = [
        "university", "college", "institute", "school of",
        "iit", "nit", "bits", "iiit",
    ]

    lines = text.splitlines()
    for line in lines:
        l = line.lower()
        if any(kw in l for kw in degree_keywords):
            return line.strip()
    for line in lines:
        l = line.lower()
        if any(kw in l for kw in college_keywords):
            return line.strip()
    return "Not found"


# ---------------------------------------------------------------------------
# Public API
# ---------------------------------------------------------------------------

def parse_resume(pdf_path: str = None) -> dict:
    """
    Parse the resume PDF and return a structured dict.

    Keys: name, skills, experience_years, education, full_text
    """
    if pdf_path is None:
        # default location relative to project root
        base_dir = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
        pdf_path = os.path.join(base_dir, "resume", "my_resume.pdf")

    if not os.path.exists(pdf_path):
        raise FileNotFoundError(
            f"Resume not found at: {pdf_path}\n"
            "Please add your resume to resume/my_resume.pdf and run again."
        )

    print(f"[Resume] Reading: {pdf_path}")
    full_text = _extract_text(pdf_path)
    lines = [l for l in full_text.splitlines() if l.strip()]

    name = _extract_name(lines)
    skills = _extract_skills(full_text)
    experience_years = _extract_experience(full_text)
    education = _extract_education(full_text)

    result = {
        "name": name,
        "skills": skills,
        "experience_years": experience_years,
        "education": education,
        "full_text": full_text,
    }

    # Pretty-print summary
    print(f"  Name            : {name}")
    print(f"  Experience      : {experience_years} year(s)")
    print(f"  Education       : {education}")
    print(f"  Skills detected : {len(skills)}")
    if skills:
        print(f"    → {', '.join(skills[:15])}" + (" ..." if len(skills) > 15 else ""))

    return result


# ---------------------------------------------------------------------------
# Quick test when run directly
# ---------------------------------------------------------------------------
if __name__ == "__main__":
    data = parse_resume()
    print("\nFull parsed data:")
    for k, v in data.items():
        if k == "full_text":
            print(f"  full_text: [{len(v)} chars]")
        else:
            print(f"  {k}: {v}")
