"""Cross-member tests on the assembled source, without external model calls."""
import json

from careerpilot.agents.preparation import DraftOutput, LivePreparation
from careerpilot.agents.verification_integration import PreparationWithReviewContext
from careerpilot.config import RuntimeConfig
from careerpilot.integrated_demo import PROJECT_ROOT, run_demo
from careerpilot.runtime import build_careerpilot


def test_merged_workflow_retrieves_and_stops_for_approval(tmp_path):
    run = run_demo(tmp_path)
    assert run.state.status == 'awaiting_approval'
    assert run.state.review.decision == 'pass'
    assert run.state.model_calls_used == 0
    assert run.state.approved_version is None
    assert run.state.max_repairs == 2
    assert run.summary['learning_enabled'] is False
    assert run.summary['feedback_reuse_ids'] == []
    assert run.summary['retrieval_attempts'] == {'skill.python': 1, 'skill.sql': 1}
    events=run.pipeline.session_trace.read(run.state.session_id)
    assert {'classify','discover','match','prepare','review'} <= {e['tool'] for e in events}


def test_actual_member3_preparation_contract_with_member2_and_member4(tmp_path):
    class FixturePreparation(LivePreparation):
        def _generate(self, instruction, message):
            # Only model transport is replaced; Member 3 parsing, guards, citations,
            # ATS rendering and feedback integration execute unchanged.
            payload=json.loads(message)
            source=payload['evidence'][0]
            sentence={'text':source['text'],'kind':'fact','evidence_ids':[source['evidence_id']]}
            return DraftOutput.model_validate({'resume_bullets':[sentence],
                'cover_paragraphs':[{'sentences':[sentence]}]})
    pipeline=build_careerpilot(
        evidence_paths=[PROJECT_ROOT/'data/sample_profiles/synthetic_candidate.json'],
        fixture_path=PROJECT_ROOT/'data/sample_jobs/greenhouse_replay.json',
        output_dir=tmp_path, config=RuntimeConfig(max_model_calls=1),
    )
    preparation=FixturePreparation(RuntimeConfig(mode='live',model='local-test-double',max_model_calls=1),
                                   feedback_lookup=pipeline.feedback.lookup_for('SYNTH-CANDIDATE-001'))
    pipeline.flow.preparation=PreparationWithReviewContext(preparation,pipeline.verifier)
    state=pipeline.flow.start('Prepare an application for a Software Engineering Intern in Singapore',[])
    pipeline.flow.select_job(state,state.matches[0].job_id)
    assert state.status == 'awaiting_approval'
    assert state.review.decision == 'pass'
    assert preparation.last_report.model_called is True
    assert state.model_calls_used == 1  # Budget reservation for the local transport double, not a real API call.
    assert state.package.claim_evidence
    assert not preparation.last_report.removed
