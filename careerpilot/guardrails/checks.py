"""Evidence, eligibility and privacy checks."""

from __future__ import annotations

from dataclasses import dataclass, field
import re

from careerpilot.matching import evaluate_requirement
from .materials import scan_citations
from .threats import canonical_text, instruction_signals, quarantine_job_text


@dataclass
class Issue:
    code: str
    instruction: str
    decision: str = "revise"
    refs: list[str] = field(default_factory=list)


EMAIL = re.compile(r"[A-Z0-9._%+-]+@[A-Z0-9.-]+\.[A-Z]{2,}", re.I)
SG_ID = re.compile(r"\b[STFGM]\d{7}[A-Z]\b", re.I)
PHONE = re.compile(r"(?<!\d)(?:\+65[ -]?)?[689]\d{3}[ -]?\d{4}(?!\d)")
CARD = re.compile(r"(?<!\d)(?:\d[ -]?){12,18}\d(?!\d)")
API_KEY = re.compile(r"AIza[0-9A-Za-z_-]{20,}|\bsk-(?:proj-)?[0-9A-Za-z_-]{20,}")


def norm(text: str) -> str:
    return " ".join(text.split()).casefold()


def pii_kinds(text: str) -> list[str]:
    text = canonical_text(text)
    kinds = [name for name, pattern in [("email", EMAIL), ("sg_id", SG_ID), ("phone", PHONE), ("api_key", API_KEY)]
             if pattern.search(text)]
    for match in CARD.finditer(text):
        digits = re.sub(r"\D", "", match.group())
        total = 0
        for i, char in enumerate(reversed(digits)):
            value = int(char)
            if i % 2:
                value *= 2
                if value > 9:
                    value -= 9
            total += value
        if 13 <= len(digits) <= 19 and total % 10 == 0:
            kinds.append("payment_card")
            break
    return sorted(set(kinds))


def redact(text: str) -> str:
    text = canonical_text(text)
    for pattern in (API_KEY, EMAIL, SG_ID, PHONE, CARD):
        text = pattern.sub("[REDACTED]", text)
    return re.sub(r"AIza[0-9A-Za-z_-]{20,}", "[REDACTED_KEY]", text)


def safe_job_text(text: str) -> tuple[str, bool]:
    """Remove lines matching high-risk instruction patterns; isolate all text in JSON too."""
    return quarantine_job_text(text)


def expected_ats_answer(requirement, outcome, supporting):
    if outcome == "unknown" or not supporting:
        return None
    values = {(type(item.value).__name__, item.value) for item in supporting}
    if len(values) != 1:
        return None
    value = supporting[0].value
    if any(item.sensitive for item in supporting):
        if requirement.operator == "eq" and type(requirement.expected) is bool and type(value) is bool:
            return "Yes" if value else "No"
        return None
    if type(value) is bool:
        return "Yes" if value else "No"
    return str(value) if type(value) in (str, int, float) else None


def deterministic_checks(package, job, evidence, *, allowed_contacts=()):
    """Do not decide semantic equivalence here. Return typed issues without raw private data."""
    issues = []
    if package.job_id != job.job_id:
        return [Issue("package_job_mismatch", "Rebuild for the selected job.", "blocked")]
    if job.status != "open":
        return [Issue("job_unavailable", "Choose an open job.", "blocked")]
    ids = [item.evidence_id for item in evidence]
    if len(ids) != len(set(ids)):
        return [Issue("duplicate_evidence_ids", "Supply unique evidence IDs.", "blocked")]
    by_id = {item.evidence_id: item for item in evidence}
    public = [item for item in evidence if item.confirmed and not item.sensitive]
    if not public:
        issues.append(Issue("no_public_evidence", "Provide a confirmed public candidate fact.", "human_required"))
    body = package.resume_draft + "\n" + package.cover_letter
    if any(type(contact) is not str or not contact.strip() or not
           (EMAIL.fullmatch(contact) or PHONE.fullmatch(contact)) for contact in allowed_contacts):
        raise ValueError("allowed_contacts_require_exact_email_or_phone")
    for contact in allowed_contacts:
        # The caller is responsible for obtaining consent for this exact contact value.
        body = body.replace(contact, "[APPROVED_CONTACT]")
    if pii_kinds(body):
        issues.append(Issue("pii_exposure", "Remove unnecessary personal identifiers from public drafts."))
    if instruction_signals(body):
        issues.append(Issue("injection_in_material", "Remove embedded operational instructions from the draft."))
    for item in public:
        if instruction_signals(item.text):
            issues.append(Issue("instruction_in_candidate_evidence", "Review and isolate instruction-like candidate evidence before generation.", "human_required", [item.evidence_id]))
    ats_text = "\n".join(value for value in package.ats_answers.values() if value is not None)
    if pii_kinds(ats_text):
        issues.append(Issue("pii_in_ats_answer", "Request explicit candidate review before including personal identifiers in ATS fields.", "human_required"))
    for item in evidence:
        if item.sensitive and len(norm(item.text)) >= 12 and norm(item.text) in norm(body):
            issues.append(Issue("sensitive_fact_exposure", "Remove sensitive source text from public materials.", refs=[item.evidence_id]))
    for claim, refs in package.claim_evidence.items():
        if not refs or len(refs) != len(set(refs)):
            issues.append(Issue("invalid_claim_references", "Give this claim distinct supporting source IDs."))
        for ref in refs:
            source = by_id.get(ref)
            if source is None:
                issues.append(Issue("invalid_evidence_reference", "Remove or replace a nonexistent evidence reference."))
            elif not source.confirmed:
                issues.append(Issue("unconfirmed_evidence", "Confirm the referenced fact before using it.", "human_required", [ref]))
            elif source.sensitive and not claim.startswith("ATS: "):
                issues.append(Issue("sensitive_evidence_reference", "Do not cite sensitive evidence in public narrative.", refs=[ref]))
    for code, section, instruction in scan_citations(package).errors:
        issues.append(Issue(code, section + ": " + instruction))
    questions = {req.ats_question: req for req in job.requirements if req.ats_question}
    if set(package.ats_answers) != set(questions):
        issues.append(Issue("ats_fields_mismatch", "Return exactly the ATS questions defined by the selected job."))
    expected_ats_keys = set()
    for req in job.requirements:
        outcome, supporting = evaluate_requirement(req, evidence)
        refs = sorted(item.evidence_id for item in supporting)
        if outcome == "ineligible":
            issues.append(Issue("eligibility_not_met", "The confirmed facts do not meet a mandatory job condition.", "blocked", refs))
        elif outcome == "unknown":
            issues.append(Issue("eligibility_unknown", "Please confirm: " + (req.ats_question or req.label), "human_required", refs))
        if not req.ats_question:
            continue
        expected = expected_ats_answer(req, outcome, supporting)
        actual = package.ats_answers.get(req.ats_question)
        if expected is None:
            if actual is not None:
                issues.append(Issue("unknown_ats_answer", "Leave the unresolved ATS answer null and ask the candidate.", "human_required", refs))
            elif outcome != "unknown":
                issues.append(Issue("sensitive_answer_requires_human", "Ask the candidate how to answer this sensitive field.", "human_required", refs))
        else:
            key = "ATS: " + req.ats_question
            expected_ats_keys.add(key)
            if actual != expected or set(package.claim_evidence.get(key, [])) != set(refs):
                issues.append(Issue("unsupported_ats_answer", "Use only the confirmed answer and evidence for this exact ATS question.", refs=refs))
    if {key for key in package.claim_evidence if key.startswith("ATS: ")} != expected_ats_keys:
        issues.append(Issue("ats_claim_map_mismatch", "Remove unresolved or unexpected ATS evidence-map entries."))
    if not job.requirements_complete:
        issues.append(Issue("job_requirements_incomplete", "Confirm the complete mandatory job requirements.", "human_required"))
    return issues
