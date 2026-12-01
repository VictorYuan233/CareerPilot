"""Member 2 · Discovery agent joining read-only ATS search and evidence matching."""

from __future__ import annotations

from pathlib import Path
from typing import Mapping

from ..matching import ReplayDiscovery
from ..schemas import CandidateEvidence, JobRecord, MatchResult, Runtime, UserGoal
from ..tools.job_search import search_greenhouse
from ..tools.retrieval import JsonEvidenceStore
from .retrieval import EvidenceRetriever, RetrievalReport


class Discovery:
    """Implement the shared DiscoveryAgent protocol for Greenhouse and local evidence.

    The agent only returns normalized, read-only job snapshots. Retrieved candidate
    evidence is merged into the caller's evidence list so the orchestrator can retain
    its IDs in the session and pass the same verified records to later agents.
    """

    mode = "replay"

    def __init__(
        self,
        boards: Mapping[str, str] | None = None,
        *,
        mode: str = "replay",
        fixture_path: str | Path | None = None,
        limit_per_board: int = 50,
        timeout: float = 15,
        http_get=None,
        retriever: EvidenceRetriever | None = None,
        candidate_evidence_paths: list[str | Path] | None = None,
    ) -> None:
        if mode not in {"live", "replay"}:
            raise ValueError("mode must be 'live' or 'replay'")
        self.mode = mode
        self.boards = dict(boards or {})
        self.fixture_path = fixture_path
        self.limit_per_board = limit_per_board
        self.timeout = timeout
        self.http_get = http_get
        if retriever is not None and candidate_evidence_paths:
            raise ValueError("Pass either retriever or candidate_evidence_paths, not both.")
        self.evidence_store = (
            JsonEvidenceStore(candidate_evidence_paths) if candidate_evidence_paths else None
        )
        search_fn = self.evidence_store.search if self.evidence_store is not None else None
        self.retriever = retriever or EvidenceRetriever(search_fn=search_fn)
        self.last_search_issues: list[dict[str, str]] = []
        self.last_retrieval_report = RetrievalReport()

    def discover(
        self,
        goal: UserGoal,
        evidence: list[CandidateEvidence],
        *,
        runtime: Runtime,
    ) -> list[JobRecord]:
        del evidence, runtime
        if not self.boards:
            self.last_search_issues = [{"board": "configuration", "error": "no_boards_configured"}]
            return []
        jobs, self.last_search_issues = search_greenhouse(
            self.boards,
            mode=self.mode,
            fixture_path=self.fixture_path,
            limit=self.limit_per_board,
            timeout=self.timeout,
            http_get=self.http_get,
        )
        # Keep only open listings and apply the same role/location rules as replay.
        return ReplayDiscovery(jobs).discover(goal, [], runtime=_NoopRuntime())

    def match(
        self,
        goal: UserGoal,
        jobs: list[JobRecord],
        evidence: list[CandidateEvidence],
        *,
        runtime: Runtime,
    ) -> list[MatchResult]:
        requirements = [requirement for job in jobs for requirement in job.requirements]
        self.last_retrieval_report = self.retriever.retrieve(requirements, evidence)

        # The orchestrator validates every MatchResult.evidence_id against the session.
        # Merge newly retrieved records into that same list before returning matches.
        known_ids = {item.evidence_id for item in evidence}
        for item in self.last_retrieval_report.evidence:
            if item.evidence_id not in known_ids:
                evidence.append(item)
                known_ids.add(item.evidence_id)

        return ReplayDiscovery([]).match(
            goal, jobs, evidence, runtime=runtime,
        )


class _NoopRuntime:
    """Discovery filtering is deterministic and makes no model request."""

    approved_feedback_ids: tuple[str, ...] = ()

    def reserve_model_call(self) -> None:
        return None
