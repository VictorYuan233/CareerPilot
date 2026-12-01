"""One entry point for the merged team; offline synthetic replay is the default."""
from dataclasses import dataclass
from pathlib import Path
from uuid import uuid4
import json

from careerpilot.config import RuntimeConfig
from careerpilot.member4_io import atomic_write
from careerpilot.runtime import build_careerpilot

PROJECT_ROOT = Path(__file__).resolve().parents[1]
DEMO_REQUEST = 'Prepare an application for a Software Engineering Intern in Singapore'


@dataclass
class IntegratedRun:
    pipeline: object
    state: object
    summary: dict
    output_dir: Path


def run_demo(output_dir=None, *, config=None, approve_package=False):
    """Run the synthetic fixture through M1, M2, M3 adapter and M4.

    In replay mode, Member 3's public preparation protocol is exercised by
    ReplayPreparation. Explicit live config selects the real LivePreparation
    implementation and semantic verifier. No approval or learning is inferred.
    """
    settings = config or RuntimeConfig()
    destination = Path(output_dir) if output_dir is not None else PROJECT_ROOT/'local-data/integrated_demo'/uuid4().hex[:12]
    pipeline = build_careerpilot(
        evidence_paths=[PROJECT_ROOT/'data/sample_profiles/synthetic_candidate.json'],
        fixture_path=PROJECT_ROOT/'data/sample_jobs/greenhouse_replay.json',
        output_dir=destination, config=settings,
    )
    state = pipeline.flow.start(DEMO_REQUEST, [])
    if state.status == 'awaiting_selection' and state.matches:
        # Pick the first synthetic fixture listing only; this is not a real user's choice.
        pipeline.flow.select_job(state, state.matches[0].job_id)
    if approve_package and state.status == 'awaiting_approval':
        pipeline.flow.approve(state, state.package.version)
    _, trace_summary = pipeline.session_trace.export(state.session_id, destination/'reports/trace')
    preparation = pipeline.flow.preparation.preparation
    retrieval = pipeline.discovery.last_retrieval_report
    summary = {
        'schema_version': 1, 'scope': 'Synthetic integration demo; no job application is submitted.',
        'mode': settings.mode, 'search_mode': 'fixture_replay', 'status': state.status,
        'decision': state.review.decision if state.review else None,
        'error_code': state.error_code,
        'error_codes': state.review.error_codes if state.review else [],
        'selected_job_id': state.selected_job_id, 'package_version': state.package.version if state.package else None,
        'repairs': state.repair_count, 'max_repairs': state.max_repairs,
        'model_calls': state.model_calls_used, 'package_approval_requested': approve_package,
        'approved_version': state.approved_version, 'feedback_reuse_ids': list(state.approved_feedback_ids),
        'learning_enabled': pipeline.learner is not None,
        'retrieval_attempts': retrieval.attempts_by_fact_key,
        'unresolved_fact_keys': retrieval.unresolved_fact_keys,
        'components': {
            'Member 1': type(pipeline.flow).__module__+'.'+type(pipeline.flow).__name__+' (inherits team Orchestrator)',
            'Member 2': type(pipeline.discovery).__module__+'.'+type(pipeline.discovery).__name__,
            'Member 3': type(preparation).__module__+'.'+type(preparation).__name__+
                        (' (offline adapter; LivePreparation source included)' if settings.mode == 'replay' else ''),
            'Member 4': type(pipeline.verifier).__module__+'.'+type(pipeline.verifier).__name__,
        },
        'trace': trace_summary,
    }
    atomic_write(destination/'reports/integrated_run.json', json.dumps(summary, indent=2))
    return IntegratedRun(pipeline, state, summary, destination)
