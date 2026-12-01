"""Conservative extraction of explicit mandatory requirements from job descriptions.

Only recognized facts inside clearly named qualification sections, or facts
introduced by an explicit mandatory phrase, are normalized. Unknown bullets
keep requirements_complete=False so the matcher returns unknown rather than
claiming that an incomplete extraction is exhaustive.
"""

from __future__ import annotations

import re

from ..schemas import JobRequirement


_SKILLS: dict[str, tuple[str, ...]] = {
    "skill.python": ("python",),
    "skill.sql": ("sql",),
    "skill.ml": ("machine learning", "ml fundamentals", "ml"),
    "skill.java": ("java",),
    "skill.javascript": ("javascript", "js"),
    "skill.typescript": ("typescript",),
    "skill.cpp": ("c++", "cpp"),
    "skill.c": ("c programming", "c language"),
    "skill.aws": ("aws", "amazon web services"),
    "skill.docker": ("docker",),
    "skill.kubernetes": ("kubernetes", "k8s"),
    "skill.git": ("git",),
    "skill.pytorch": ("pytorch",),
    "skill.tensorflow": ("tensorflow",),
    "skill.linux": ("linux",),
    "skill.react": ("react", "react.js"),
    "skill.nodejs": ("node.js", "nodejs"),
}

_SECTION_HEADINGS = {
    "requirements",
    "minimum requirements",
    "minimum qualifications",
    "basic qualifications",
    "required qualifications",
    "required skills",
    "required experience",
    "core qualifications",
    "essential criteria",
    "must have",
    "what you will need",
    "what you'll need",
    "what we are looking for",
    "what we're looking for",
    "qualifications",
}
_OPTIONAL = re.compile(r"\b(preferred|nice to have|nice-to-have|bonus|ideally|a plus|optional|not required|not mandatory|not a requirement)\b", re.I)
_BULLET = re.compile(r"^\s*(?:[-*•▪◦]|\d+[.)])\s*")


def _has_term(text: str, term: str) -> bool:
    return re.search(r"(?<![\w+#])" + re.escape(term) + r"(?![\w+#])", text, re.I) is not None


def _requirement_from_line(line: str) -> list[JobRequirement]:
    """Map only explicitly named skills and experience thresholds to known fact keys."""
    found: list[JobRequirement] = []
    normalized = line.casefold()

    upper_years = re.search(
        r"\b(?:at most|no more than|up to|maximum(?: of)?)\s+"
        r"(\d+(?:\.\d+)?)\s+(?:years?|yrs?)"
        r"(?:\s+of\s+(?:professional\s+)?experience)?",
        normalized,
    )
    lower_years = re.search(
        r"\b(?:(?:at least|minimum(?: of)?|min\.?)\s+)?"
        r"(\d+(?:\.\d+)?)\s*\+?\s+(?:years?|yrs?)"
        r"(?:\s+of\s+(?:professional\s+)?experience)?",
        normalized,
    )
    if upper_years:
        value = float(upper_years.group(1))
        if value.is_integer():
            value = int(value)
        found.append(JobRequirement(
            fact_key="experience.professional_years",
            label=f"At most {value:g} years of experience",
            operator="lte",
            expected=value,
            category="experience_years",
        ))
    elif lower_years and not re.search(r"\b(?:more than|over)\s+\d", normalized):
        value = float(lower_years.group(1))
        if value.is_integer():
            value = int(value)
        found.append(JobRequirement(
            fact_key="experience.professional_years",
            label=f"At least {value:g} years of experience",
            operator="gte",
            expected=value,
            category="experience_years",
        ))

    for fact_key, aliases in _SKILLS.items():
        if any(_has_term(normalized, alias) for alias in aliases):
            label = aliases[0]
            found.append(JobRequirement(
                fact_key=fact_key,
                label=f"{label.title()} skill",
            ))
    return found

def _line_is_fully_mapped(line: str) -> bool:
    """Reject a line that mixes recognized facts with unsupported conditions."""
    remaining = line.casefold()
    for aliases in _SKILLS.values():
        for alias in aliases:
            remaining = re.sub(
                r"(?<![\w+#])" + re.escape(alias) + r"(?![\w+#])",
                " ",
                remaining,
                flags=re.I,
            )
    remaining = re.sub(
        r"\b(?:(?:at least|minimum(?: of)?|min\.?|at most|no more than|up to|maximum(?: of)?)\s+)?"
        r"\d+(?:\.\d+)?\s*\+?\s+(?:years?|yrs?)"
        r"(?:\s+of\s+(?:professional\s+)?experience)?\b",
        " ",
        remaining,
        flags=re.I,
    )
    allowed = {
        "a", "an", "and", "or", "the", "of", "in", "with", "for", "to",
        "must", "have", "has", "required", "mandatory", "minimum", "at",
        "least", "proficiency", "proficient", "proficiently", "experience",
        "experienced", "knowledge", "familiarity", "familiar", "skills",
        "skill", "programming", "fundamentals", "basic", "strong", "good",
        "working", "understanding", "ability", "using", "use", "plus",
        "years", "year", "professional",
    }
    words = re.findall(r"[a-z]+", remaining)
    return all(word in allowed for word in words)


def normalize_job_requirements(description: str) -> tuple[list[JobRequirement], bool]:
    """Return recognized mandatory conditions and whether extraction is complete.

    Completeness is true only when at least one clearly labeled qualification
    section exists and every non-optional line in every such section can be
    safely mapped. Explicit mandatory conditions outside those sections make
    the inventory incomplete.
    """
    lines = [line.strip() for line in (description or "").splitlines() if line.strip()]
    requirements: list[JobRequirement] = []
    complete_section_found = False
    complete = True
    in_required_section = False
    section_lines: list[str] = []
    section_complete = True

    for line in lines:
        heading = re.sub(r"[:\s]+$", "", line).casefold()
        plain = _BULLET.sub("", line).strip()
        if heading in _SECTION_HEADINGS:
            if in_required_section and (not section_lines or not section_complete):
                complete = False
            in_required_section = True
            complete_section_found = True
            section_lines = []
            section_complete = True
            continue

        # A short heading ends the previous qualification section.
        if in_required_section and (
            heading in {"responsibilities", "what you will do", "what you'll do",
                        "about the role", "benefits", "preferred qualifications",
                        "nice to have", "about us"}
        ):
            if not section_lines or not section_complete:
                complete = False
            in_required_section = False
            continue

        clauses = [part.strip() for part in re.split(r"[;,]", plain) if part.strip()]
        if in_required_section:
            section_lines.append(plain)
            if re.search(r"\bor\b", plain, re.I):
                section_complete = False
                continue
            for clause in clauses:
                if _OPTIONAL.search(clause):
                    continue
                extracted = _requirement_from_line(clause)
                if not extracted or not _line_is_fully_mapped(clause):
                    section_complete = False
                requirements.extend(extracted)
        else:
            if re.search(r"\bor\b", plain, re.I):
                complete = False
                continue
            for clause in clauses:
                if _OPTIONAL.search(clause):
                    continue
                explicit_mandatory = re.search(
                    r"\b(must|need to|needs to|have to|required|mandatory|essential|minimum requirement|minimum of|minimum|min\.?|at least|at most|no more than|up to|maximum)\b",
                    clause,
                    re.I,
                )
                if explicit_mandatory:
                    # A mandatory condition outside the labeled section means the
                    # section alone cannot be treated as an exhaustive inventory.
                    complete = False
                    requirements.extend(_requirement_from_line(clause))

    if in_required_section and (not section_lines or not section_complete):
        complete = False
    if not complete_section_found:
        complete = False

    unique: dict[str, JobRequirement] = {}
    for requirement in requirements:
        unique.setdefault(requirement.fact_key, requirement)
    return list(unique.values()), complete
