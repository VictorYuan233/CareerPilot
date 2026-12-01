"""Learning adapters around the team's existing public protocols."""

import hashlib
import json
from pathlib import Path

from careerpilot.guardrails.checks import deterministic_checks, pii_kinds
from careerpilot.guardrails.threats import instruction_signals
from careerpilot.matching import evaluate_requirement
from careerpilot.observability.session_trace import ObservableOrchestrator
from .bandit import Context, ContextualBandit

INSTRUCTIONS = {
    "source_first": "Rebuild from confirmed public evidence and remove unsupported claims. Preserve evidence tags and required ATS answers.",
    "minimal_edit": "Resolve the listed findings with the smallest edit. Keep accurate facts and citation IDs; introduce no new facts.",
    "job_focus": "Prioritize confirmed evidence relevant to the posted requirements. Preserve truthful qualifications and citation IDs.",
}


def error_group(codes):
    text = " ".join(codes)
    if any(word in text for word in ["pii", "sensitive", "injection", "instruction"]):
        return "safety"
    if any(word in text for word in ["unsupported", "ambiguous", "eligibility", "unconfirmed"]):
        return "factual"
    if any(word in text for word in ["citation", "reference", "unmapped", "map"]):
        return "citation"
    return "style" if codes else "none"


def encode_context(state, job, evidence, review, *, phase, live):
    title = job.title.casefold()
    family = "data" if any(term in title for term in ["data", "machine learning", " ai "]) else (
        "software" if any(term in title for term in ["software", "developer", "engineering"]) else "other")
    public = [row for row in evidence if row.confirmed and not row.sensitive]
    return Context(family=family, error=error_group(review.error_codes if review else []),
                   coverage="rich" if len(public) >= 2 else "sparse",
                   history="retry" if state.repair_count else "initial", phase=phase,
                   environment="live" if live else "offline")


def action_mask(config, state, job, evidence, context, *, live):
    """The policy chooses only writing strategies; it cannot alter these gates."""
    if job.status != "open" or not job.requirements_complete:
        return []
    if any(evaluate_requirement(req, evidence)[0] != "eligible" for req in job.requirements):
        return []
    public = [row for row in evidence if row.confirmed and not row.sensitive]
    if not public or any(instruction_signals(row.text) or pii_kinds(row.text) for row in public):
        return []
    if live and state.max_model_calls - state.model_calls_used < 2:
        return []
    if context.phase == "repair" and state.repair_count >= state.max_repairs:
        return []
    allowed = list(dict.fromkeys(config.approved_actions))
    return [a for a in allowed if a == "source_first"] if context.error == "safety" else allowed


class LearningController:
    def __init__(self, directory, config, feedback_store, *, candidate_key, model_config):
        self.config = config
        self.feedback_store = feedback_store
        self.candidate_key = candidate_key
        self.live = model_config.mode == "live"
        fingerprint = hashlib.sha256(str(model_config.model).encode()).hexdigest()[:10]
        self.path = Path(directory) / (model_config.mode + "-" + fingerprint + ".json")
        self.log_path = Path(directory) / "learning_events.jsonl"
        self.policy = None
        self.last_error = None
        self.last_outcome = None
        try:
            self.policy = ContextualBandit(self.path, training=config.training, seed=config.seed)
        except (OSError, ValueError):
            self.last_error = "policy_unavailable"

    def owner(self, state):
        return hashlib.sha256((state.session_id + "|" + self.candidate_key + "|" +
                               str(state.selected_job_id)).encode()).hexdigest()

    def select(self, runtime, job, evidence, review, *, phase):
        state = runtime.state
        context = encode_context(state, job, evidence, review, phase=phase, live=self.live)
        allowed = action_mask(self.config, state, job, evidence, context, live=self.live)
        if self.policy is None:
            return None
        try:
            old = self.policy.pending_for(self.owner(state))
            if old is not None and old.action not in allowed:
                self.policy.finish(old, None, reason="shield_override")
                return None
            if not allowed:
                return None
            return self.policy.choose(context, allowed, owner=self.owner(state),
                                      version=state.package.version if state.package else 1,
                                      start_repairs=state.repair_count)
        except (OSError, ValueError):
            self.last_error = "policy_unavailable"
            return None

    def feedback_ids(self, runtime, choice):
        ids = tuple(runtime.approved_feedback_ids)
        if choice is None or not ids:
            return ids
        examples = self.feedback_store.resolve(ids, candidate_key=self.candidate_key)
        categories = {
            "source_first": ("truth", "experience", "evidence"),
            "minimal_edit": ("concise", "format", "style"),
            "job_focus": ("job", "relevance", "tailor"),
        }[choice.action]
        ordered = sorted(examples, key=lambda item: not any(word in item.category.casefold() for word in categories))
        return tuple(item.feedback_id for item in ordered[:3])

    def observe(self, state):
        if self.policy is None or state.status not in {"completed", "rejected", "blocked", "exhausted"}:
            return
        choice = self.policy.pending_for(self.owner(state))
        if choice is None:
            return
        codes = {event.error_code for event in state.trace if event.error_code}
        codes.update(state.review.error_codes if state.review else [])
        infra = bool(codes & {"semantic_review_failed", "incomplete_semantic_review", "invalid_judge_reference",
                              "invalid_unmapped_quote", "revision_review_missing", "budget_exhausted", "agent_call_failed"})
        job = next((row for row in state.jobs if row.job_id == state.selected_job_id), None)
        approved = bool(state.package and state.approved_version == state.package.version and
                        state.status == "completed" and any(
                            row.action == "package" and row.valid and row.package_version == state.package.version
                            and row.job_id == state.selected_job_id for row in state.approvals))
        safe = bool(job and state.package and state.review and state.review.decision == "pass"
                    and state.package == state.reviewed_package and job == state.reviewed_job
                    and state.reviewed_evidence is not None
                    and sorted(state.evidence, key=lambda row: row.evidence_id) == state.reviewed_evidence
                    and not deterministic_checks(state.package, job, state.evidence))
        repairs = state.repair_count - choice.start_repairs
        efficient = repairs <= self.config.reward_max_repairs and state.model_calls_used <= self.config.reward_max_calls
        reward = None if infra else int(approved and safe and efficient)
        outcome = {"token": choice.token, "context": choice.context.key, "action": choice.action,
                   "reward": reward, "approved": approved, "safe": safe, "repairs": repairs,
                   "model_calls": state.model_calls_used, "efficient": efficient,
                   "training": self.config.training, "censored": infra}
        try:
            changed = self.policy.finish(choice, reward, reason="infrastructure" if infra else state.status)
            if changed:
                self.log_path.parent.mkdir(parents=True, exist_ok=True)
                with self.log_path.open("a", encoding="utf-8") as stream:
                    stream.write(json.dumps(outcome) + "\n")
                self.last_outcome = outcome
        except (OSError, ValueError):
            self.last_error = "policy_update_failed"


class RuntimeView:
    def __init__(self, runtime, ids):
        self.runtime = runtime
        self.approved_feedback_ids = tuple(ids)

    def __getattr__(self, name):
        return getattr(self.runtime, name)


class LearningPreparation:
    def __init__(self, preparation, verifier, learner):
        self.preparation = preparation
        self.verifier = verifier
        self.learner = learner

    @property
    def last_usage(self):
        return getattr(self.preparation, "last_usage", {})

    @property
    def last_report(self):
        return getattr(self.preparation, "last_report", None)

    def prepare(self, goal, job, evidence, previous, review, *, runtime):
        choice = None
        if runtime.approved_feedback_ids:
            choice = self.learner.select(runtime, job, evidence, review, phase="feedback")
        selected = RuntimeView(runtime, self.learner.feedback_ids(runtime, choice))
        package = self.preparation.prepare(goal, job, evidence, previous, review, runtime=selected)
        self.verifier.set_revision_context(previous, review, package, runtime=runtime)
        return package


class LearningVerifier:
    def __init__(self, verifier, learner):
        self.verifier = verifier
        self.learner = learner

    def __getattr__(self, name):
        return getattr(self.verifier, name)

    def review(self, package, job, evidence, *, runtime):
        result = self.verifier.review(package, job, evidence, runtime=runtime)
        if result.decision == "revise":
            choice = self.learner.select(runtime, job, evidence, result, phase="repair")
            if choice is not None:
                result = result.model_copy(deep=True)
                result.repair_instructions.append("M4 strategy: " + choice.action + ". " + INSTRUCTIONS[choice.action])
        return result


class LearningOrchestrator(ObservableOrchestrator):
    def __init__(self, *args, learner, **kwargs):
        self.learner = learner
        super().__init__(*args, **kwargs)

    def _flush(self, state):
        state = super()._flush(state)
        self.learner.observe(state)
        return state
