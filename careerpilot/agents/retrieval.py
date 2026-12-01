"""Member 2 · Agentic evidence sufficiency checks and bounded retrieval retries."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Iterable

from ..matching import evaluate_requirement
from ..schemas import CandidateEvidence, JobRequirement
from ..tools.retrieval import EvidenceSearch, JsonEvidenceStore


@dataclass
class RetrievalReport:
    """Auditable retrieval outcome; contains IDs and fact keys, not source text."""

    evidence: list[CandidateEvidence] = field(default_factory=list)
    sufficient_fact_keys: list[str] = field(default_factory=list)
    unresolved_fact_keys: list[str] = field(default_factory=list)
    attempts_by_fact_key: dict[str, int] = field(default_factory=dict)
    errors_by_fact_key: dict[str, str] = field(default_factory=dict)


class EvidenceRetriever:
    """Check existing evidence, query an approved source and retry bounded gaps."""

    def __init__(
        self,
        search_fn: EvidenceSearch | None = None,
        *,
        max_retries: int = 1,
    ) -> None:
        if max_retries < 0 or max_retries > 3:
            raise ValueError("max_retries must be between 0 and 3")
        self.search_fn = search_fn
        self.max_retries = max_retries

    @staticmethod
    def _unique(records: Iterable[CandidateEvidence]) -> list[CandidateEvidence]:
        found: dict[str, CandidateEvidence] = {}
        for record in records:
            previous = found.get(record.evidence_id)
            if previous is not None and previous != record:
                raise ValueError("duplicate_evidence_id_conflict")
            found.setdefault(record.evidence_id, record)
        return list(found.values())

    def retrieve(
        self,
        requirements: list[JobRequirement],
        seed_evidence: list[CandidateEvidence],
    ) -> RetrievalReport:
        """Check sufficiency for each requirement and retry only unresolved keys."""
        evidence = self._unique(seed_evidence)
        report = RetrievalReport(evidence=evidence)
        unique_requirements: dict[str, JobRequirement] = {}
        for requirement in requirements:
            unique_requirements.setdefault(requirement.fact_key, requirement)

        for fact_key, requirement in unique_requirements.items():
            outcome, _ = evaluate_requirement(requirement, evidence)
            attempts = 0

            while outcome == "unknown" and self.search_fn is not None and attempts < self.max_retries:
                attempts += 1
                try:
                    retrieved = list(self.search_fn(fact_key))
                    evidence = self._unique([*evidence, *retrieved])
                except Exception:
                    report.errors_by_fact_key[fact_key] = "retrieval_source_error"
                    break
                outcome, _ = evaluate_requirement(requirement, evidence)

            report.attempts_by_fact_key[fact_key] = attempts
            if outcome == "eligible":
                report.sufficient_fact_keys.append(fact_key)
            elif outcome == "unknown":
                # An explicit mismatch is not a retrieval gap; it is a match failure.
                report.unresolved_fact_keys.append(fact_key)

        report.evidence = evidence
        return report


__all__ = ["EvidenceRetriever", "EvidenceSearch", "JsonEvidenceStore", "RetrievalReport"]
