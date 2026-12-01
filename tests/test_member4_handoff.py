"""Member 3/4 integration: offline fixtures, not a claim of real model accuracy."""

import json
from pathlib import Path
import tempfile
import unittest

from careerpilot.agents.judges import ExactEvidenceJudge
from careerpilot.agents.verification import CareerPilotVerifier
from careerpilot.agents.verification_integration import PreparationWithReviewContext
from careerpilot.config import RuntimeConfig
from careerpilot.guardrails.checks import deterministic_checks
from careerpilot.memory.feedback_store import FeedbackStore
from careerpilot.orchestrator import Orchestrator
from careerpilot.replay import ReplayDiscovery, ReplayPreparation
from careerpilot.schemas import ApplicationPackage, ReviewResult
from careerpilot.session import BudgetRuntime, SessionState
from evaluation.member4_cases import demo_inputs

try:
    from careerpilot.agents import LivePreparation
    from careerpilot.agents.preparation import DraftOutput
    HAS_MEMBER3 = True
except ImportError:
    HAS_MEMBER3 = False


class SemanticFixtureJudge(ExactEvidenceJudge):
    mode = "handoff_test_fixture"
    def judge(self, payload):
        self.payload = payload
        result = super().judge(payload)
        # Test the integration contract, NOT semantic model quality.
        for finding in result.findings:
            finding.verdict = "supported"
        result.coverage_uncertain = False
        if payload.get("revision_context"):
            result.revision_followed = "yes"
        return result


class HandoffTests(unittest.TestCase):
    def test_multi_source_tag_with_spaces(self):
        p,j,e = demo_inputs()
        claim = "Completed Python coursework and used SQL in a database course."
        p.resume_draft += "\n- " + claim + " [CP-EV-001, CP-EV-003]"
        p.claim_evidence[claim] = ["CP-EV-001", "CP-EV-003"]
        issues = deterministic_checks(p,j,e)
        self.assertFalse(any("citation" in issue.code or issue.code == "unmapped_claim" for issue in issues))
        judge = SemanticFixtureJudge()
        result = CareerPilotVerifier(judge).review(p,j,e,runtime=BudgetRuntime(SessionState()))
        self.assertEqual(result.decision,"pass")

    def test_inline_tag_must_match_same_sentence_map(self):
        p,j,e = demo_inputs()
        p.resume_draft = p.resume_draft.replace("[CP-EV-001]","[CP-EV-003]",1)
        result = CareerPilotVerifier().review(p,j,e,runtime=BudgetRuntime(SessionState()))
        self.assertIn("citation_map_mismatch", result.error_codes)

    def test_plain_aspiration_is_not_a_missing_citation_error(self):
        p,j,e=demo_inputs()
        p.cover_letter += "\n\nI hope to contribute to the team and learn from its projects."
        issues=deterministic_checks(p,j,e)
        self.assertFalse(any(issue.code in {"unmapped_claim","missing_inline_citation"} for issue in issues))
        result=CareerPilotVerifier(SemanticFixtureJudge()).review(p,j,e,runtime=BudgetRuntime(SessionState()))
        self.assertEqual(result.decision,"pass")

    def test_feedback_lookup_returns_member3_fields(self):
        with tempfile.TemporaryDirectory() as folder:
            store=FeedbackStore(Path(folder)/"feedback.json")
            item=store.propose(candidate_key="SYNTH-CANDIDATE-001",category="truthfulness",
                               lesson="Keep coursework distinct from employment.",before="Professional engineer.",after="Course project participant.")
            store.approve(item.feedback_id,candidate_key="SYNTH-CANDIDATE-001",explicit_consent=True)
            lookup=store.lookup_for("SYNTH-CANDIDATE-001")
            row=lookup([item.feedback_id])[0]
            self.assertEqual(set(row),{"before","after","note"})
            self.assertEqual(row["note"],item.lesson)
            with self.assertRaises(ValueError):
                store.lookup_for("OTHER-CANDIDATE")([item.feedback_id])

    def test_version_bump_without_change_is_not_a_repair(self):
        p,j,e=demo_inputs()
        rt=BudgetRuntime(SessionState())
        verifier=CareerPilotVerifier()
        v2=p.model_copy(deep=True)
        v2.version=2
        verifier.set_revision_context(p,ReviewResult(decision="revise",repair_instructions=["Shorten the cover letter."]),v2,runtime=rt)
        result=verifier.review(v2,j,e,runtime=rt)
        self.assertIn("revision_not_applied",result.error_codes)

    def test_semantic_reviewer_can_reject_a_superficial_revision(self):
        p,j,e=demo_inputs()
        v2=p.model_copy(deep=True)
        v2.version=2
        v2.cover_letter += "\n\nI hope to contribute."
        class IgnoredRevision(SemanticFixtureJudge):
            def judge(self,payload):
                result=super().judge(payload)
                result.revision_followed="no"
                return result
        judge=IgnoredRevision()
        verifier=CareerPilotVerifier(judge)
        rt=BudgetRuntime(SessionState())
        verifier.set_revision_context(p,ReviewResult(decision="revise",repair_instructions=["Focus on Python coursework, not SQL."]),v2,runtime=rt)
        result=verifier.review(v2,j,e,runtime=rt)
        self.assertEqual(result.decision,"revise")
        self.assertIn("revision_not_followed",result.error_codes)
        self.assertIn("previous_materials",judge.payload["revision_context"])

    def test_revision_context_does_not_cross_sessions(self):
        p,j,e=demo_inputs()
        v2=p.model_copy(deep=True)
        v2.version=2
        verifier=CareerPilotVerifier()
        verifier.set_revision_context(p,ReviewResult(decision="revise",repair_instructions=["Change the draft."]),v2,runtime=BudgetRuntime(SessionState()))
        result=verifier.review(v2,j,e,runtime=BudgetRuntime(SessionState()))
        self.assertEqual(result.decision,"pass")

    @unittest.skipUnless(HAS_MEMBER3,"Member 3 branch not installed")
    def test_member3_exports_are_preserved(self):
        from careerpilot.agents import LivePreparation as exported
        self.assertIs(exported,LivePreparation)

    @unittest.skipUnless(HAS_MEMBER3,"Member 3 branch not installed")
    def test_member3_real_exported_sample_has_no_format_errors(self):
        path=Path(__file__).resolve().parents[1]/"docs/samples/confirmed-authorisation/CP-JOB-001_v1.json"
        if not path.exists():
            self.skipTest("Member 3 exported sample unavailable")
        p,j,e=demo_inputs()
        sample=ApplicationPackage.model_validate(json.loads(path.read_text())["package"])
        self.assertEqual(deterministic_checks(sample,j,e),[])
        result=CareerPilotVerifier(SemanticFixtureJudge()).review(sample,j,e,runtime=BudgetRuntime(SessionState()))
        self.assertEqual(result.decision,"pass")

    @unittest.skipUnless(HAS_MEMBER3,"Member 3 branch not installed")
    def test_member3_feedback_generation_and_review_contract(self):
        class LocalPreparation(LivePreparation):
            def _generate(self,instruction,message):
                self.captured=json.loads(message)
                return DraftOutput.model_validate({
                    "resume_bullets":[{"text":"Completed Python coursework and used SQL in a database course.","kind":"fact","evidence_ids":["CP-EV-001","CP-EV-003"]}],
                    "cover_paragraphs":[{"sentences":[
                        {"text":"I hope to contribute to the team.","kind":"aspiration","evidence_ids":[]},
                        {"text":"Completed Python coursework and used SQL in a database course.","kind":"fact","evidence_ids":["CP-EV-001","CP-EV-003"]}]}]})
        p,j,e=demo_inputs()
        with tempfile.TemporaryDirectory() as folder:
            store=FeedbackStore(Path(folder)/"feedback.json")
            item=store.propose(candidate_key="SYNTH-CANDIDATE-001",category="truthfulness",lesson="Do not invent employment.",before="Expert.",after="Completed coursework.")
            store.approve(item.feedback_id,candidate_key="SYNTH-CANDIDATE-001",explicit_consent=True)
            preparation=LocalPreparation(RuntimeConfig(mode="live",model="fixture-not-a-real-model",max_model_calls=2),
                                         feedback_lookup=store.lookup_for("SYNTH-CANDIDATE-001"))
            verifier=CareerPilotVerifier(SemanticFixtureJudge(),feedback_store=store)
            flow=Orchestrator(ReplayDiscovery(),PreparationWithReviewContext(preparation,verifier),verifier,max_model_calls=2)
            state=flow.start("Prepare an application for this job",e,jobs=[j],approved_feedback_ids=[item.feedback_id])
            self.assertEqual(state.status,"awaiting_approval")
            self.assertEqual(state.review.decision,"pass")
            self.assertEqual(preparation.captured["approved_feedback_examples"][0]["note"],item.lesson)
            self.assertEqual(preparation.last_report.feedback_ids_used,[item.feedback_id])
            self.assertIn("[CP-EV-001, CP-EV-003]",state.package.resume_draft)


if __name__=="__main__":
    unittest.main()
