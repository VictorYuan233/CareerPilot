"""Member 3's sentence-level citations, including comma-separated source IDs."""

from dataclasses import dataclass, field
import re

TAG = re.compile(r"\[([A-Za-z0-9_.:,\s-]+)\]")


def normalized(text):
    return " ".join(text.split()).casefold()


@dataclass
class MaterialScan:
    seen_claims: set = field(default_factory=set)
    errors: list = field(default_factory=list)


def scan_citations(package):
    """Compare tags to mapped sentences. Never infer that an untagged aspiration is a fact."""
    claims = {claim: refs for claim, refs in package.claim_evidence.items()
              if not claim.startswith("ATS: ")}
    result = MaterialScan()
    for section, body in [("resume", package.resume_draft), ("cover", package.cover_letter)]:
        for tag in TAG.finditer(body):
            prefix = normalized(body[:tag.start()])
            matches = [claim for claim in claims if prefix.endswith(normalized(claim))]
            if not matches:
                result.errors.append(("citation_without_mapped_claim", section, "Map the complete factual sentence immediately before each evidence tag."))
                continue
            claim = max(matches, key=lambda text: len(normalized(text)))
            refs = [value.strip() for value in tag.group(1).split(",")]
            if not all(refs) or len(refs) != len(set(refs)) or set(refs) != set(claims[claim]):
                result.errors.append(("citation_map_mismatch", section, "Make the inline evidence tag match claim_evidence for the same sentence."))
            result.seen_claims.add(claim)
        for line in body.splitlines():
            if line.strip().startswith("- ") and not TAG.search(line):
                result.errors.append(("unmapped_claim", section, "Remove the unsupported claim, or tag and map the factual bullet to verified evidence."))
    for claim in claims:
        if claim not in result.seen_claims:
            result.errors.append(("missing_inline_citation", "materials", "Add the evidence tag immediately after this mapped factual sentence: " + claim))
    return result


def remaining_narrative(package, job):
    """Conservative offline coverage check. Arbitrary prose still needs a semantic reviewer."""
    allowed = {
        normalized(f"# Resume draft for {job['title']}"),
        normalized(f"# Cover letter draft for {job['title']} at {job['company']}"),
        normalized(f"Selected role: {job['title']} at {job['company']}."),
        normalized("Source-backed candidate details follow."),
        normalized("No confirmed, non-sensitive profile evidence is available yet."),
        normalized("## Relevant evidence"), normalized("Dear Hiring Team,"),
        normalized("Sincerely,"), normalized("The candidate"),
    }
    residual = []
    claims = [c for c in package['claims']]
    for body in package['materials'].values():
        body = TAG.sub("", body)
        for claim in sorted(claims, key=len, reverse=True):
            body = re.sub(re.escape(claim), "", body, flags=re.I)
        for line in body.splitlines():
            value = line.strip().removeprefix("- ").strip()
            if value and value != "-" and normalized(value) not in allowed:
                residual.append(value)
    return residual
