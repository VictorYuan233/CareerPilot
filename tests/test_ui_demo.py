"""Offline tests for the demo interface: it must drive the real workflow and add no rules of its own."""

from pathlib import Path

import pytest

from careerpilot.config import RuntimeConfig
from careerpilot.ui import render as R
from careerpilot.ui.demo import DemoSession

ROOT = Path(__file__).resolve().parents[1]


@pytest.fixture()
def session(tmp_path):
    return DemoSession(RuntimeConfig(max_model_calls=7), ROOT, tmp_path)


def _start_and_pick_docker_job(session):
    session.start("Find internships in Singapore and prepare an application")
    assert session.state.status == "awaiting_selection"
    return next(m.job_id for m in session.state.matches if "Docker skill" in " ".join(m.gaps))


def test_shortlist_shows_all_three_matching_states(session):
    session.start("Find internships in Singapore and prepare an application")
    states = {m.eligibility for m in session.state.matches}
    assert states == {"eligible", "unknown"}
    gaps = " ".join(g for m in session.state.matches for g in m.gaps)
    assert "Docker skill" in gaps and "not been completely structured" in gaps
    assert all(value != "gh:sample-board:3005" for _, value in R.job_choices(session))


def test_missing_evidence_is_asked_then_drafted_and_approved(session):
    session.select(_start_and_pick_docker_job(session))
    assert session.state.status == "awaiting_clarification"
    assert session.open_fact_keys() == ["skill.docker"]

    session.answer(True)
    assert session.state.status == "awaiting_approval", session.message
    added = [e for e in session.state.evidence if e.fact_key == "skill.docker"]
    assert added and added[0].confirmed and added[0].boolean_value is True

    session.approve()
    assert session.state.status == "completed"
    assert session.state.approved_version == session.state.package.version


def test_answer_no_stops_the_application(session):
    session.select(_start_and_pick_docker_job(session))
    session.answer(False)
    assert session.state.status == "blocked"
    assert session.state.error_code == "ineligible_job"


def test_revision_invalidates_the_previous_approval(session):
    session.start("Find internships in Singapore and prepare an application")
    session.select("gh:sample-board:3001")
    session.approve()
    assert session.state.status == "completed"
    session.revise("Make the cover letter shorter.")
    package_approvals = [a for a in session.state.approvals if a.action == "package"]
    assert package_approvals and not package_approvals[-1].valid
    assert session.state.approved_version is None


def test_ambiguous_listing_cannot_be_answered_with_yes_or_no(session):
    session.start("Find internships in Singapore and prepare an application")
    ambiguous = next(m.job_id for m in session.state.matches if "structured" in " ".join(m.gaps))
    session.select(ambiguous)
    assert session.state.status == "awaiting_clarification"
    session.answer(True)
    assert session.state.status == "awaiting_clarification"
    assert "cannot be confirmed" in session.message
    session.reject()
    assert session.state.status == "rejected"


def test_out_of_order_actions_are_refused_with_a_message(session):
    session.approve()
    assert "start a workflow first" in session.message
    session.start("Find internships in Singapore and prepare an application")
    session.approve()
    assert "awaiting_selection" in session.message
    assert session.state.status == "awaiting_selection"


def test_feedback_needs_consent_and_is_reused_in_the_next_run(session):
    session.propose_feedback("tone", "Keep claims modest.", "Expert engineer.", "Completed coursework.", False)
    assert session.approved_feedback_ids() == []
    session.propose_feedback("tone", "Keep claims modest.", "Expert engineer.", "Completed coursework.", True)
    approved = session.approved_feedback_ids()
    assert len(approved) == 1
    session.start("Find internships in Singapore and prepare an application", reuse_feedback=True)
    assert session.run.used_feedback == approved


def test_feedback_with_personal_data_is_quarantined(session):
    session.propose_feedback("tone", "Email alex.tan@example.com for details.", "", "", True)
    assert "quarantined" in session.message
    assert session.approved_feedback_ids() == []


def test_render_escapes_text_and_links_evidence_tags(session):
    session.select(_start_and_pick_docker_job(session))
    session.answer(True)
    page = R.package_html(session)
    assert "cp-tag" in page and "CP-EV-001" in page
    evidence = {e.evidence_id: e for e in session.state.evidence}
    assert "&lt;script&gt;" in R.cite("<script>x</script> [CP-EV-001]", evidence)
    for fragment in (R.status_banner(session), R.goal_html(session.state), R.plan_html(session.state),
                     R.shortlist_html(session), R.retrieval_html(session), R.review_html(session.state),
                     R.approvals_html(session.state), R.trace_html(session.state)):
        assert isinstance(fragment, str) and fragment


def test_usage_ledger_totals(session):
    session.start("Find internships in Singapore and prepare an application")
    rows = session.usage_rows()
    assert rows[-1]["run"] == "TOTAL" and rows[-1]["model calls"] == 0


def test_gradio_app_builds(tmp_path):
    pytest.importorskip("gradio")
    from careerpilot.ui import build_app
    demo = build_app(RuntimeConfig(max_model_calls=7), ROOT, tmp_path)
    assert demo is not None


def test_retrieval_history_shows_the_gap_and_the_answer(session):
    session.select(_start_and_pick_docker_job(session))
    session.answer(True)
    labels = [label for label, _ in session.run.retrievals]
    assert labels == ["During discovery", "After the candidate's answer"]
    first, after = (report for _, report in session.run.retrievals)
    assert "skill.docker" in first.unresolved_fact_keys
    assert "skill.docker" in after.sufficient_fact_keys
