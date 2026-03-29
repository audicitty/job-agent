"""
applicator/message_template.py
Generates cover letters / application messages — no API needed.
"""


def generate_cover_letter(
    candidate_name: str,
    top_skills: list[str],
    company_name: str,
    job_title: str,
) -> str:
    """
    Returns a professional cover letter under 150 words.

    Parameters
    ----------
    candidate_name : str   – Full name from resume
    top_skills     : list  – Up to 3 relevant skills
    company_name   : str   – Target company name
    job_title      : str   – Role being applied to
    """
    # Ensure we have at most 3 skills and they read nicely
    skills = [s for s in top_skills if s][:3]
    if len(skills) == 0:
        skills_str = "my technical expertise"
    elif len(skills) == 1:
        skills_str = skills[0]
    elif len(skills) == 2:
        skills_str = f"{skills[0]} and {skills[1]}"
    else:
        skills_str = f"{skills[0]}, {skills[1]}, and {skills[2]}"

    letter = (
        f"Dear Hiring Team at {company_name},\n\n"
        f"I am excited to apply for the {job_title} role at {company_name}. "
        f"My background in {skills_str} aligns closely with the skills your team is looking for, "
        f"and I am eager to contribute meaningfully from day one.\n\n"
        f"Throughout my experience I have applied these skills to build reliable, "
        f"scalable solutions that deliver real impact. "
        f"I am a quick learner who thrives in collaborative environments and is always "
        f"looking to grow.\n\n"
        f"I would welcome the opportunity to discuss how I can add value to {company_name}. "
        f"Thank you for considering my application.\n\n"
        f"Best regards,\n{candidate_name}"
    )
    return letter
