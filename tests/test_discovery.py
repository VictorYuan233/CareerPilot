"""Member 2 · Discovery protocol integration tests."""

import json

from careerpilot.agents.discovery import Discovery
from careerpilot.agents.retrieval import EvidenceRetriever
from careerpilot.schemas import CandidateEvidence, JobRecord, JobRequirement, UserGoal
from careerpilot.session import BudgetRuntime, SessionState


def fact(key, value):
    return CandidateEvidence(
        evidence_id="ev-1", source_id="profile-1", text="Python experience",
        provenance="Synthetic fixture", confirmed=True, sensitive=False,
        fact_key=key, boolean_value=value if type(value) is bool else None,
        fact_value=None if type(value) is bool else value,
    )


def job():
    from datetime import datetime, timezone

    return JobRecord(
        job_id="gh:acme:1", title="Python Intern", company="Acme",
        location="Singapore", source_url="https://example.org/jobs/1",
        description="Python internship", fetched_at=datetime.now(timezone.utc),
        status="open",
        requirements=[JobRequirement(fact_key="skill.python", label="Python skill")],
        requirements_complete=True,
    )


def runtime():
    return BudgetRuntime(SessionState())


def test_discovery_uses_replay_fixture_and_returns_normalized_jobs(tmp_path):
    path = tmp_path / "jobs.json"
    path.write_text(json.dumps({"boards": {"acme": {"jobs": [{
        "id": 1, "title": "Python Intern",
        "absolute_url": "https://boards.greenhouse.io/acme/jobs/1",
        "location": {"name": "Singapore"}, "content": "<p>Python role</p>",
    }]}}}), encoding="utf-8")
    agent = Discovery({"Acme": "acme"}, fixture_path=path)
    jobs = agent.discover(UserGoal(intent="search", target_roles=["Python intern"]), [], runtime=runtime())
    assert [item.job_id for item in jobs] == ["gh:acme:1"]
    assert agent.last_search_issues == []


def test_match_uses_retrieved_evidence_and_existing_three_state_matcher():
    def retrieve(key):
        return [fact(key, True)]

    agent = Discovery(retriever=EvidenceRetriever(retrieve, max_retries=1))
    evidence = []
    results = agent.match(UserGoal(intent="match"), [job()], evidence, runtime=runtime())
    assert results[0].eligibility == "eligible"
    assert results[0].evidence_ids == ["ev-1"]
    assert [item.evidence_id for item in evidence] == ["ev-1"]
    assert agent.last_retrieval_report.sufficient_fact_keys == ["skill.python"]


def test_match_keeps_missing_evidence_unknown_and_reports_gap():
    agent = Discovery()
    results = agent.match(UserGoal(intent="match"), [job()], [], runtime=runtime())
    assert results[0].eligibility == "unknown"
    assert agent.last_retrieval_report.unresolved_fact_keys == ["skill.python"]



def test_discovery_can_retrieve_from_an_explicit_local_candidate_file(tmp_path):
    evidence_path = tmp_path / "candidate.json"
    evidence_path.write_text(json.dumps({"evidence": [
        fact("skill.python", True).model_dump(),
    ]}), encoding="utf-8")
    agent = Discovery(candidate_evidence_paths=[evidence_path])
    session_evidence = []
    results = agent.match(
        UserGoal(intent="match"), [job()], session_evidence, runtime=runtime(),
    )
    assert results[0].eligibility == "eligible"
    assert [item.evidence_id for item in session_evidence] == ["ev-1"]
    assert agent.last_retrieval_report.attempts_by_fact_key == {"skill.python": 1}


def test_discovery_reports_missing_ats_configuration():
    agent = Discovery()
    jobs = agent.discover(
        UserGoal(intent="search", target_roles=["Python intern"]), [], runtime=runtime(),
    )
    assert jobs == []
    assert agent.last_search_issues == [
        {"board": "configuration", "error": "no_boards_configured"}
    ]


def test_orchestrator_accepts_retrieved_evidence_ids_from_discovery(tmp_path):
    from careerpilot.orchestrator import Orchestrator

    evidence_path = tmp_path / "candidate.json"
    evidence_path.write_text(json.dumps({"evidence": [
        fact("skill.python", True).model_dump(),
    ]}), encoding="utf-8")
    discovery = Discovery(candidate_evidence_paths=[evidence_path])

    class MatchClassifier:
        mode = "replay"

        def classify(self, text, *, known_job=False):
            return UserGoal(intent="match")

    flow = Orchestrator(discovery, object(), object(), classifier=MatchClassifier())
    state = flow.start("Assess this supplied job", [], [job()])

    assert state.status == "completed"
    assert state.matches[0].eligibility == "eligible"
    assert [item.evidence_id for item in state.evidence] == ["ev-1"]
