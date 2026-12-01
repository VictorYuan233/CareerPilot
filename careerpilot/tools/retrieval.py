"""Read-only candidate evidence source adapters for Member 2 retrieval."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Callable, Iterable

from pydantic import TypeAdapter

from ..schemas import CandidateEvidence


EvidenceSearch = Callable[[str], Iterable[CandidateEvidence]]


class JsonEvidenceStore:
    """Local index over explicitly approved candidate evidence JSON files.

    Each file must contain an 'evidence' array of CandidateEvidence records.
    Search uses exact normalized fact keys and never infers or confirms facts
    from free-form text. Invalid or conflicting sources are reported at query
    time so the agent can preserve an unknown result instead of crashing.
    """

    def __init__(self, paths: Iterable[str | Path]) -> None:
        self._records: list[CandidateEvidence] = []
        self._errors: list[str] = []
        seen: dict[str, CandidateEvidence] = {}
        conflicts: set[str] = set()

        for source_path in paths:
            try:
                payload = json.loads(Path(source_path).read_text(encoding="utf-8"))
                rows = payload.get("evidence") if isinstance(payload, dict) else None
                if not isinstance(rows, list):
                    raise ValueError("invalid_evidence_file")
                records = TypeAdapter(list[CandidateEvidence]).validate_python(rows)
            except Exception:
                # Do not expose source paths, candidate text or exception details.
                self._errors.append("candidate_evidence_source_invalid")
                continue

            for record in records:
                previous = seen.get(record.evidence_id)
                if previous is not None and previous != record:
                    conflicts.add(record.evidence_id)
                    self._errors.append("duplicate_evidence_id_conflict")
                    continue
                if previous is None:
                    seen[record.evidence_id] = record
                    self._records.append(record.model_copy(deep=True))

        self._records = [
            record for record in self._records if record.evidence_id not in conflicts
        ]

    def search(self, fact_key: str) -> list[CandidateEvidence]:
        """Return exact fact-key matches or report unavailable source data."""
        found = [
            record.model_copy(deep=True)
            for record in self._records
            if record.fact_key == fact_key
        ]
        if self._errors:
            raise RuntimeError("candidate_evidence_source_unavailable")
        return found
