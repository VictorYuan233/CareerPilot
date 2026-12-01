"""State holder for the demo interface.

``DemoSession`` drives the existing four-agent workflow through Member 1's public
orchestrator methods (start, select_job, clarify, approve, revise, reject). It adds
no decision logic of its own: every rule still lives in the agents, so the interface
can only show what the workflow decided.
"""

from __future__ import annotations

import copy
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from careerpilot.config import RuntimeConfig
from careerpilot.matching import evaluate_requirement
from careerpilot.runtime import build_careerpilot
from careerpilot.schemas import CandidateEvidence, JobRecord

CANDIDATE_KEY = "SYNTH-CANDIDATE-001"
DEFAULT_REQUEST = "Find internships in Singapore and prepare an application"
EXAMPLE_REQUESTS = [
    DEFAULT_REQUEST,
    "Find AI engineering internships in Singapore and prepare an application",
    "Prepare an application for a Software Engineering Intern in Singapore",
]
FEEDBACK_CATEGORIES = ["experience_exaggeration", "tone", "relevance", "formatting"]


@dataclass
class Run:
    """One workflow session started from the interface."""

    label: str
    pipeline: Any
    state: Any
    used_feedback: list[str] = field(default_factory=list)
    retrievals: list[tuple[str, Any]] = field(default_factory=list)


class DemoSession:
    """One browser session of the demo interface."""

    def __init__(self, config: RuntimeConfig, root: Path, output_dir: Path, *,
                 fixture: Path | None = None, profile: Path | None = None) -> None:
        self.config = config
        self.root = Path(root)
        self.output_dir = Path(output_dir)
        self.fixture = Path(fixture or self.root / "data/sample_jobs/greenhouse_ui_demo.json")
        self.profile = Path(profile or self.root / "data/sample_profiles/synthetic_candidate.json")
        self.runs: list[Run] = []
        self.extra_usage: list[dict[str, Any]] = []   # verifier checks outside a workflow run
        self.message = ""
        self._clarifications = 0
        # The feedback store lives in the session folder, so approved lessons carry over
        # to the next workflow run (in-context learning across sessions).
        self._feedback_pipeline = self._new_pipeline()

    # ------------------------------------------------------------------ setup
    @property
    def live(self) -> bool:
        return self.config.mode == "live"

    def _new_pipeline(self):
        return build_careerpilot(evidence_paths=[self.profile], fixture_path=self.fixture,
                                 output_dir=self.output_dir, config=self.config,
                                 candidate_key=CANDIDATE_KEY)

    @property
    def run(self) -> Run | None:
        return self.runs[-1] if self.runs else None

    @property
    def state(self):
        return self.run.state if self.run else None

    @property
    def pipeline(self):
        return self.run.pipeline if self.run else self._feedback_pipeline

    def _act(self, label: str, action) -> None:
        """Run one orchestrator call; show refusals as a message instead of a crash."""
        self.message = ""
        try:
            action()
        except Exception as error:  # the workflow's own validation errors
            self.message = f"{label}: {error}"

    # ---------------------------------------------------------- workflow steps
    def start(self, request: str, *, reuse_feedback: bool = False) -> None:
        request = (request or "").strip() or DEFAULT_REQUEST
        pipeline = self._new_pipeline()
        feedback_ids = self.approved_feedback_ids() if reuse_feedback else []
        holder: dict[str, Any] = {}

        def go():
            holder["state"] = pipeline.flow.start(request, [], approved_feedback_ids=feedback_ids)

        self._act("Start", go)
        if "state" in holder:
            self.runs.append(Run(request, pipeline, holder["state"], feedback_ids))
            self._snapshot_retrieval("During discovery")

    def _snapshot_retrieval(self, label: str) -> None:
        report = self.run.pipeline.discovery.last_retrieval_report
        if report.attempts_by_fact_key:
            self.run.retrievals.append((label, copy.deepcopy(report)))

    def select(self, job_id: str | None) -> None:
        if not self._require("awaiting_selection", "Select a job"):
            return
        if not job_id:
            self.message = "Select a job: choose one row of the shortlist first."
            return
        self._act("Select a job", lambda: self.pipeline.flow.select_job(self.state, job_id))

    def answer(self, confirmed: bool) -> None:
        """Checkpoint 2: the candidate answers the missing-evidence question."""
        if not self._require("awaiting_clarification", "Answer"):
            return
        keys = self.open_fact_keys()
        if not keys:
            self.message = ("This listing has conditions that cannot be confirmed with a yes/no fact "
                            "(for example 'Python or R'). Reject it or start again and choose another job.")
            return
        existing = {item.fact_key: item for item in self.state.evidence if item.fact_key}
        updates = []
        for key in keys:
            self._clarifications += 1
            text = (f"The candidate {'confirmed' if confirmed else 'did not confirm'} "
                    f"{self.requirement_label(key)} at the clarification checkpoint.")
            if key in existing:
                record = existing[key].model_copy(update={
                    "text": text, "confirmed": True, "boolean_value": confirmed,
                    "provenance": "Candidate answer in the demo interface."})
            else:
                record = CandidateEvidence(
                    evidence_id=f"CP-EV-UI-{self._clarifications:03d}",
                    source_id="SYNTH-UI-CONFIRMATION", text=text,
                    provenance="Candidate answer in the demo interface.",
                    confirmed=True, sensitive=False, fact_key=key, boolean_value=confirmed)
            updates.append(record)
        self._act("Answer", lambda: self.pipeline.flow.clarify(self.state, updates))
        self._snapshot_retrieval("After the candidate's answer")

    def approve(self) -> None:
        if not self._require("awaiting_approval", "Approve"):
            return
        self._act("Approve", lambda: self.pipeline.flow.approve(self.state, self.state.package.version))

    def revise(self, instructions: str) -> None:
        if self.state is None or self.state.status not in {"awaiting_approval", "completed"}:
            self.message = "Request a revision: there is no reviewed draft yet."
            return
        if not (instructions or "").strip():
            self.message = "Request a revision: write what should change."
            return
        self._act("Request a revision", lambda: self.pipeline.flow.revise(self.state, instructions))

    def reject(self) -> None:
        if self.state is None:
            self.message = "Reject: start a workflow first."
            return
        self._act("Reject", lambda: self.pipeline.flow.reject(self.state))

    def _require(self, status: str, label: str) -> bool:
        if self.state is None:
            self.message = f"{label}: start a workflow first."
            return False
        if self.state.status != status:
            self.message = f"{label}: the workflow is at '{self.state.status}', not '{status}'."
            return False
        return True

    # --------------------------------------------------------------- queries
    def selected_job(self) -> JobRecord | None:
        if self.state is None or not self.state.selected_job_id:
            return None
        return next((job for job in self.state.jobs if job.job_id == self.state.selected_job_id), None)

    def job(self, job_id: str) -> JobRecord | None:
        return next((job for job in (self.state.jobs if self.state else []) if job.job_id == job_id), None)

    def open_fact_keys(self) -> list[str]:
        """Yes/no requirements of the selected job that the evidence cannot settle."""
        job = self.selected_job()
        if job is None:
            return []
        return [req.fact_key for req in job.requirements
                if isinstance(req.expected, bool)
                and evaluate_requirement(req, self.state.evidence)[0] == "unknown"]

    def requirement_label(self, fact_key: str) -> str:
        job = self.selected_job()
        for req in (job.requirements if job else []):
            if req.fact_key == fact_key:
                return req.label
        return fact_key

    def preparation_agent(self):
        """Member 3's agent inside the review-context wrapper (LivePreparation in live mode)."""
        if self.run is None:
            return None
        prep = self.run.pipeline.flow.preparation
        return getattr(prep, "preparation", prep)

    def guard_removals(self) -> list[dict[str, str]]:
        report = getattr(self.preparation_agent(), "last_report", None)
        return [{"code": item.code, "sentence": item.text} for item in getattr(report, "removed", [])]

    def feedback_rows(self) -> list[dict[str, Any]]:
        store = self.pipeline.feedback
        return [{"id": item.feedback_id, "category": item.category, "lesson": item.lesson,
                 "status": item.status} for item in store._load().values()]

    def approved_feedback_ids(self) -> list[str]:
        return [row["id"] for row in self.feedback_rows() if row["status"] == "approved"]

    def propose_feedback(self, category: str, lesson: str, before: str, after: str, consent: bool) -> None:
        self.message = ""
        try:
            item = self.pipeline.feedback.propose(candidate_key=CANDIDATE_KEY, category=category or "relevance",
                                                  lesson=lesson, before=before or "", after=after or "")
            if item.status == "quarantined":
                self.message = "Feedback quarantined: it contained personal data and will never be reused."
            elif consent:
                self.pipeline.feedback.approve(item.feedback_id, candidate_key=CANDIDATE_KEY,
                                               explicit_consent=True)
                self.message = f"{item.feedback_id} approved for reuse in later drafts and reviews."
            else:
                self.message = f"{item.feedback_id} saved as pending: without consent it is never reused."
        except Exception as error:
            self.message = f"Feedback refused: {error}"

    def usage_rows(self) -> list[dict[str, Any]]:
        rows = []
        for index, run in enumerate(self.runs, start=1):
            tokens = sum(e.model_usage.get("total_token_count", 0) for e in run.state.trace if e.model_usage)
            rows.append({"run": f"{index} · workflow", "request": run.label,
                         "model calls": run.state.model_calls_used, "tokens": tokens})
        rows.extend(self.extra_usage)
        rows.append({"run": "TOTAL", "request": "",
                     "model calls": sum(r["model calls"] for r in rows),
                     "tokens": sum(r["tokens"] for r in rows)})
        return rows

    def record_usage(self, label: str, calls: int, usage: dict | None) -> None:
        self.extra_usage.append({"run": label, "request": "", "model calls": calls,
                                 "tokens": (usage or {}).get("total_token_count", 0) if calls else 0})

    def fresh_dir(self, name: str) -> Path:
        path = self.output_dir / f"{name}-{time.strftime('%H%M%S')}-{len(self.extra_usage)}"
        path.mkdir(parents=True, exist_ok=True)
        return path
