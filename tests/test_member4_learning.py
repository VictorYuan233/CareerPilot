"""Strategy learning and unchanged team interfaces; all data are synthetic."""

import json
from pathlib import Path
import tempfile
import unittest

from careerpilot.agents.preparation import LivePreparation, DraftOutput
from careerpilot.config import RuntimeConfig
from careerpilot.learning.bandit import ACTIONS, Context, ContextualBandit, LearningConfig
from careerpilot.learning.runtime import action_mask, LearningPreparation
from careerpilot.runtime import build_careerpilot as build_member4, interface_report
from careerpilot.replay import ReplayPreparation
from careerpilot.schemas import ReviewResult, UserGoal
from careerpilot.session import BudgetRuntime, SessionState
from evaluation.member4_cases import demo_inputs
from evaluation.member4_learning import run_simulation

ROOT = Path(__file__).resolve().parents[1]
PROFILE = ROOT / "data/sample_profiles/synthetic_candidate.json"
CONTEXT = Context(family="software", error="citation", coverage="rich", history="initial",
                  phase="repair", environment="offline")


class BanditTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.path = Path(self.temp.name) / "policy.json"
        self.policy = ContextualBandit(self.path, training=True, seed=7)

    def test_selected_arm_updates_and_survives_reload(self):
        choice = self.policy.choose(CONTEXT, ["source_first"], owner="one")
        self.policy.finish(choice, 1, reason="completed")
        loaded = ContextualBandit(self.path)
        self.assertEqual(loaded.counts(CONTEXT, "source_first").alpha, 2)
        self.assertEqual(loaded.counts(CONTEXT, "minimal_edit").alpha, 1)

    def test_duplicate_reward_does_not_update_twice(self):
        choice = self.policy.choose(CONTEXT, ["source_first"], owner="one")
        self.assertTrue(self.policy.finish(choice, 0, reason="rejected"))
        self.assertFalse(self.policy.finish(choice, 0, reason="rejected"))
        self.assertEqual(self.policy.counts(CONTEXT, "source_first").beta, 2)

    def test_contexts_do_not_share_counts(self):
        choice = self.policy.choose(CONTEXT, ["source_first"], owner="one")
        self.policy.finish(choice, 1, reason="completed")
        other = CONTEXT.model_copy(update={"family": "data"})
        self.assertEqual(self.policy.counts(other, "source_first").alpha, 1)

    def test_frozen_evaluation_does_not_write_policy(self):
        choice = self.policy.choose(CONTEXT, ["source_first"], owner="one")
        self.policy.finish(choice, 1, reason="completed")
        original = self.path.read_bytes()
        frozen = ContextualBandit(self.path, training=False, seed=8)
        selected = frozen.choose(CONTEXT, ACTIONS, owner="eval")
        frozen.finish(selected, 1, reason="frozen")
        self.assertEqual(original, self.path.read_bytes())

    def test_censored_trial_does_not_change_counts(self):
        choice = self.policy.choose(CONTEXT, ["source_first"], owner="one")
        self.policy.finish(choice, None, reason="infrastructure")
        self.assertEqual(self.policy.counts(CONTEXT, "source_first").alpha, 1)
        self.assertEqual(self.policy.counts(CONTEXT, "source_first").beta, 1)

    def test_same_application_reuses_pending_choice(self):
        first = self.policy.choose(CONTEXT, ACTIONS, owner="one")
        second = self.policy.choose(CONTEXT, ACTIONS, owner="one")
        self.assertEqual(first, second)

    def test_fractional_rewards_are_not_bernoulli_observations(self):
        choice = self.policy.choose(CONTEXT, ACTIONS, owner="one")
        with self.assertRaises(ValueError):
            self.policy.finish(choice, .8, reason="invalid")

    def test_unrecorded_or_modified_choice_is_rejected(self):
        choice = self.policy.choose(CONTEXT, ["source_first"], owner="one")
        with self.assertRaises(ValueError):
            self.policy.finish(choice.model_copy(update={"action": "job_focus"}), 1, reason="changed")

    def test_empty_mask_chooses_nothing(self):
        self.assertIsNone(self.policy.choose(CONTEXT, [], owner="one"))
        self.assertFalse(self.path.exists())

    def test_changed_mask_cannot_reuse_a_disallowed_pending_action(self):
        self.policy.choose(CONTEXT, ["source_first"], owner="one")
        with self.assertRaises(ValueError):
            self.policy.choose(CONTEXT, ["job_focus"], owner="one")


class LearningIntegrationTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.config = LearningConfig(approved_actions=("source_first",), explicit_action_consent=True,
                                     training=True, seed=7)
        self.pipeline = build_member4(evidence_paths=[PROFILE], output_dir=self.temp.name,
                                      learning=self.config)
        self.package, self.job, self.evidence = demo_inputs()

    def repair_flow(self):
        class BadFirst(ReplayPreparation):
            def prepare(self, *args, **kwargs):
                package = super().prepare(*args, **kwargs)
                if args[3] is None:
                    package.resume_draft += "\n- Invented management experience."
                return package
        self.pipeline.flow.preparation = LearningPreparation(BadFirst(), self.pipeline.verifier,
                                                             self.pipeline.learner)
        state = self.pipeline.flow.start("Prepare an application for this job", self.evidence, jobs=[self.job])
        self.assertEqual(state.status, "awaiting_approval")
        return state

    def test_action_catalog_requires_explicit_consent(self):
        with self.assertRaises(ValueError):
            LearningConfig(approved_actions=ACTIONS)

    def test_pass_alone_does_not_update_and_approval_updates_once(self):
        state = self.repair_flow()
        policy = self.pipeline.learner.policy
        choice = policy.pending_for(self.pipeline.learner.owner(state))
        self.assertEqual(policy.counts(choice.context, choice.action).alpha, 1)
        self.pipeline.flow.approve(state, state.package.version)
        self.assertEqual(self.pipeline.learner.last_outcome["reward"], 1)
        self.pipeline.learner.observe(state)
        self.assertEqual(policy.counts(choice.context, choice.action).alpha, 2)

    def test_human_rejection_updates_failure(self):
        state = self.repair_flow()
        choice = self.pipeline.learner.policy.pending_for(self.pipeline.learner.owner(state))
        self.pipeline.flow.reject(state)
        self.assertEqual(self.pipeline.learner.last_outcome["reward"], 0)
        self.assertEqual(self.pipeline.learner.policy.counts(choice.context, choice.action).beta, 2)

    def test_changed_version_cannot_earn_approval_reward(self):
        state = self.repair_flow()
        state.package.cover_letter += "\nUnexpected edit."
        self.pipeline.flow.approve(state, state.package.version)
        self.assertEqual(state.status, "blocked")
        self.assertEqual(self.pipeline.learner.last_outcome["reward"], 0)

    def test_unknown_qualification_masks_every_action(self):
        evidence = [row for row in self.evidence if row.fact_key != "work.sg"]
        state = SessionState()
        self.assertEqual(action_mask(self.config, state, self.job, evidence, CONTEXT, live=False), [])

    def test_privacy_findings_allow_only_source_first(self):
        config = self.config.model_copy(update={"approved_actions": ACTIONS})
        state = SessionState()
        context = CONTEXT.model_copy(update={"error": "safety"})
        self.assertEqual(action_mask(config, state, self.job, self.evidence, context, live=False), ["source_first"])

    def test_insufficient_live_budget_and_repair_limit_mask_actions(self):
        state = SessionState(max_model_calls=1)
        self.assertEqual(action_mask(self.config, state, self.job, self.evidence, CONTEXT, live=True), [])
        state.repair_count = state.max_repairs
        self.assertEqual(action_mask(self.config, state, self.job, self.evidence, CONTEXT, live=False), [])

    def test_policy_corruption_falls_back_to_original_verifier(self):
        self.pipeline.learner.path.parent.mkdir(parents=True, exist_ok=True)
        self.pipeline.learner.path.write_text("broken", encoding="utf-8")
        pipeline = build_member4(evidence_paths=[PROFILE], output_dir=self.temp.name, learning=self.config)
        state = pipeline.flow.start("Prepare an application for this job", self.evidence, jobs=[self.job])
        self.assertEqual(state.status, "awaiting_approval")
        self.assertEqual(pipeline.learner.last_error, "policy_unavailable")

    def test_repair_instructions_use_existing_review_contract(self):
        state = SessionState(evidence=self.evidence, jobs=[self.job], selected_job_id=self.job.job_id)
        bad = self.package.model_copy(deep=True)
        bad.resume_draft += "\n- Invented management experience."
        state.package = bad
        result = self.pipeline.verifier.review(bad, self.job, self.evidence, runtime=BudgetRuntime(state))
        self.assertEqual(result.decision, "revise")
        self.assertIn("M4 strategy: source_first", result.repair_instructions[-1])
        self.assertEqual(set(result.model_dump()), {"decision", "error_codes", "evidence_refs", "repair_instructions"})

    def test_feedback_ordering_reaches_member3_without_changing_approved_ids(self):
        store = self.pipeline.feedback
        ids = []
        for category in ["style", "truthfulness"]:
            row = store.propose(candidate_key="SYNTH-CANDIDATE-001", category=category,
                                lesson="Use accurate coursework wording.", before="Experienced.", after="Studied Python.")
            store.approve(row.feedback_id, candidate_key="SYNTH-CANDIDATE-001", explicit_consent=True)
            ids.append(row.feedback_id)
        class Capture(LivePreparation):
            def _generate(self, instruction, message):
                self.message = json.loads(message)
                return DraftOutput.model_validate({"resume_bullets": [], "cover_paragraphs": []})
        preparation = Capture(RuntimeConfig(mode="live", model="fixture-only", max_model_calls=1),
                              feedback_lookup=store.lookup_for("SYNTH-CANDIDATE-001"))
        wrapper = LearningPreparation(preparation, self.pipeline.verifier, self.pipeline.learner)
        state = SessionState(evidence=self.evidence, jobs=[self.job], selected_job_id=self.job.job_id,
                             approved_feedback_ids=ids, max_model_calls=1)
        wrapper.prepare(UserGoal(intent="prepare"), self.job, self.evidence, None, None, runtime=BudgetRuntime(state))
        self.assertEqual(preparation.last_report.feedback_ids_used, list(reversed(ids)))
        self.assertEqual(state.approved_feedback_ids, ids)
        self.assertEqual(state.model_calls_used, 1)

    def test_reward_efficiency_condition_can_reject_an_approved_expensive_trial(self):
        self.pipeline.learner.config = self.config.model_copy(update={"reward_max_repairs": 0})
        state = self.repair_flow()
        self.pipeline.flow.approve(state, state.package.version)
        self.assertTrue(self.pipeline.learner.last_outcome["approved"])
        self.assertFalse(self.pipeline.learner.last_outcome["efficient"])
        self.assertEqual(self.pipeline.learner.last_outcome["reward"], 0)

    def test_episode_log_contains_no_material_or_candidate_text(self):
        state = self.repair_flow()
        self.pipeline.flow.approve(state, state.package.version)
        log = self.pipeline.learner.log_path.read_text(encoding="utf-8")
        self.assertNotIn(self.evidence[0].text, log)
        self.assertNotIn(self.job.title, log)
        self.assertNotIn("SYNTH-CANDIDATE-001", log)

    def test_infrastructure_error_is_censored(self):
        state = self.repair_flow()
        state.review = ReviewResult(decision="blocked", error_codes=["semantic_review_failed"])
        state.status = "blocked"
        self.pipeline.learner.observe(state)
        self.assertIsNone(self.pipeline.learner.last_outcome["reward"])


class SimulationTests(unittest.TestCase):
    def test_simulator_updates_then_freezes_without_model_calls(self):
        with tempfile.TemporaryDirectory() as directory:
            report = run_simulation(directory, episodes=80, evaluation_episodes=20)
            self.assertTrue(report["policy_frozen_during_evaluation"])
            self.assertEqual(report["model_calls"], 0)
            self.assertNotEqual(report["before_selection_probabilities"], report["after_selection_probabilities"])
            self.assertEqual(sum(row["total"] for row in report["evaluation"].values()), 60)


if __name__ == "__main__":
    unittest.main()
