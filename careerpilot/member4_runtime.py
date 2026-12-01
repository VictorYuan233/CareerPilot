"""Wire M2 discovery, M3 preparation and M4 review into M1's workflow."""

from dataclasses import dataclass
from pathlib import Path

from careerpilot.agents.discovery import Discovery
from careerpilot.agents.judges import AdkSemanticJudge, ExactEvidenceJudge
from careerpilot.agents.preparation import LivePreparation
from careerpilot.agents.retrieval import EvidenceRetriever
from careerpilot.agents.verification import CareerPilotVerifier
from careerpilot.agents.verification_integration import PreparationWithReviewContext
from careerpilot.config import RuntimeConfig
from careerpilot.memory.feedback_store import FeedbackStore
from careerpilot.observability.member4_trace import Member4Trace
from careerpilot.observability.session_trace import ObservableOrchestrator, SessionTrace
from careerpilot.replay import ReplayPreparation
from careerpilot.tools.retrieval import JsonEvidenceStore
from careerpilot.learning.runtime import LearningController, LearningPreparation, LearningVerifier, LearningOrchestrator


@dataclass
class Member4Pipeline:
    flow: ObservableOrchestrator
    discovery: Discovery
    verifier: CareerPilotVerifier
    feedback: FeedbackStore
    session_trace: SessionTrace
    evidence_search: object
    learner: object = None


def build_member4(*, evidence_paths, output_dir, boards=None, config=None,
                 fixture_path=None, search_mode="replay", evidence_search=None,
                 candidate_key="SYNTH-CANDIDATE-001", learning=None, learning_dir=None):
    settings = config or RuntimeConfig()
    output = Path(output_dir)
    search = evidence_search or JsonEvidenceStore(evidence_paths).search
    discovery = Discovery(
        boards={"Synthetic Company": "sample-board"} if boards is None else boards,
        mode=search_mode, fixture_path=fixture_path,
        retriever=EvidenceRetriever(search_fn=search, max_retries=1),
    )
    feedback = FeedbackStore(output / "feedback.json")
    live = settings.mode == "live"
    judge = AdkSemanticJudge(settings) if live else ExactEvidenceJudge()
    verifier = CareerPilotVerifier(
        judge, feedback_store=feedback, candidate_key=candidate_key,
        trace=Member4Trace(output / "verification.jsonl"),
    )
    preparation = (LivePreparation(settings, max_output_tokens=settings.max_output_tokens,
                                   feedback_lookup=feedback.lookup_for(candidate_key))
                   if live else ReplayPreparation())
    session_trace = SessionTrace(output / "sessions.jsonl", mode="live" if live else "offline")
    learner = None
    if learning is None:
        flow = ObservableOrchestrator(
            discovery, PreparationWithReviewContext(preparation, verifier), verifier,
            config=settings, session_trace=session_trace,
        )
    else:
        learner = LearningController(Path(learning_dir) if learning_dir is not None else output / "learning", learning, feedback,
                                     candidate_key=candidate_key, model_config=settings)
        verifier = LearningVerifier(verifier, learner)
        flow = LearningOrchestrator(
            discovery, LearningPreparation(preparation, verifier, learner), verifier,
            config=settings, session_trace=session_trace, learner=learner,
        )
    return Member4Pipeline(flow, discovery, verifier, feedback, session_trace, search, learner)
