"""Member 2 · Evidence retrieval sufficiency and retry tests."""

from careerpilot.agents.retrieval import EvidenceRetriever
from careerpilot.tools.retrieval import JsonEvidenceStore
from careerpilot.schemas import CandidateEvidence, JobRequirement


def evidence(key, value, evidence_id="ev-1", *, confirmed=True):
    return CandidateEvidence(
        evidence_id=evidence_id,
        source_id="profile-1",
        text=f"Candidate fact for {key}.",
        provenance="Synthetic test fixture",
        confirmed=confirmed,
        sensitive=False,
        fact_key=key,
        boolean_value=value if type(value) is bool else None,
        fact_value=None if type(value) is bool else value,
    )


def requirement(key="skill.python"):
    return JobRequirement(fact_key=key, label="Python skill")


def test_seed_evidence_satisfies_requirement_without_retry():
    report = EvidenceRetriever(max_retries=2).retrieve(
        [requirement()], [evidence("skill.python", True)],
    )
    assert report.sufficient_fact_keys == ["skill.python"]
    assert report.unresolved_fact_keys == []
    assert report.attempts_by_fact_key == {"skill.python": 0}


def test_missing_evidence_triggers_bounded_retry_and_can_be_resolved():
    calls = []

    def search(key):
        calls.append(key)
        return [evidence(key, True, "retrieved-1")]

    report = EvidenceRetriever(search, max_retries=2).retrieve([requirement()], [])
    assert calls == ["skill.python"]
    assert report.sufficient_fact_keys == ["skill.python"]
    assert report.attempts_by_fact_key == {"skill.python": 1}
    assert [item.evidence_id for item in report.evidence] == ["retrieved-1"]


def test_unconfirmed_retrieval_remains_unknown_after_retry_budget():
    calls = []

    def search(key):
        calls.append(key)
        return [evidence(key, True, "unconfirmed", confirmed=False)]

    report = EvidenceRetriever(search, max_retries=2).retrieve([requirement()], [])
    assert calls == ["skill.python", "skill.python"]
    assert report.unresolved_fact_keys == ["skill.python"]
    assert report.attempts_by_fact_key == {"skill.python": 2}


def test_explicit_negative_fact_is_not_retried_as_a_retrieval_gap():
    calls = []
    report = EvidenceRetriever(lambda key: calls.append(key) or [], max_retries=3).retrieve(
        [requirement()], [evidence("skill.python", False)],
    )
    assert calls == []
    assert report.unresolved_fact_keys == []
    assert report.sufficient_fact_keys == []


def test_retrieval_error_is_recorded_and_gap_is_preserved():
    def search(key):
        raise OSError("private source detail must not enter the report")

    report = EvidenceRetriever(search, max_retries=2).retrieve([requirement()], [])
    assert report.unresolved_fact_keys == ["skill.python"]
    assert report.errors_by_fact_key == {"skill.python": "retrieval_source_error"}
    assert "private source detail" not in str(report.__dict__)


def test_duplicate_requirement_keys_are_retrieved_once():
    report = EvidenceRetriever().retrieve(
        [requirement(), requirement()], [evidence("skill.python", True)],
    )
    assert report.attempts_by_fact_key == {"skill.python": 0}


def test_retry_count_is_bounded():
    import pytest

    with pytest.raises(ValueError, match="max_retries"):
        EvidenceRetriever(max_retries=4)



def test_json_evidence_store_retrieves_only_exact_fact_keys(tmp_path):
    import json

    source = tmp_path / "candidate.json"
    source.write_text(json.dumps({"evidence": [
        evidence("skill.python", True, "python-1").model_dump(),
        evidence("skill.sql", True, "sql-1").model_dump(),
    ]}), encoding="utf-8")
    store = JsonEvidenceStore([source])
    assert [item.evidence_id for item in store.search("skill.python")] == ["python-1"]
    assert store.search("skill.missing") == []


def test_json_evidence_store_handles_malformed_source_as_a_retrieval_error(tmp_path):
    source = tmp_path / "candidate.json"
    source.write_text('{"private": "candidate secret"}', encoding="utf-8")
    store = JsonEvidenceStore([source])
    report = EvidenceRetriever(store.search, max_retries=1).retrieve([requirement()], [])
    assert report.unresolved_fact_keys == ["skill.python"]
    assert report.errors_by_fact_key == {"skill.python": "retrieval_source_error"}
    assert "candidate secret" not in str(report)


def test_json_evidence_store_excludes_conflicting_duplicate_ids(tmp_path):
    import json

    first = tmp_path / "first.json"
    second = tmp_path / "second.json"
    first.write_text(json.dumps({"evidence": [
        evidence("skill.python", True, "same-id").model_dump(),
    ]}), encoding="utf-8")
    second.write_text(json.dumps({"evidence": [
        evidence("skill.python", False, "same-id").model_dump(),
    ]}), encoding="utf-8")
    store = JsonEvidenceStore([first, second])
    report = EvidenceRetriever(store.search, max_retries=1).retrieve([requirement()], [])
    assert report.unresolved_fact_keys == ["skill.python"]
    assert report.errors_by_fact_key == {"skill.python": "retrieval_source_error"}
    assert report.evidence == []


def test_json_evidence_store_does_not_trust_partial_sources(tmp_path):
    import json

    valid = tmp_path / "valid.json"
    invalid = tmp_path / "invalid.json"
    valid.write_text(json.dumps({"evidence": [
        evidence("skill.python", True, "valid-1").model_dump(),
    ]}), encoding="utf-8")
    invalid.write_text('{"not_evidence": []}', encoding="utf-8")
    store = JsonEvidenceStore([valid, invalid])
    report = EvidenceRetriever(store.search, max_retries=1).retrieve([requirement()], [])
    assert report.sufficient_fact_keys == []
    assert report.unresolved_fact_keys == ["skill.python"]
    assert report.errors_by_fact_key == {"skill.python": "retrieval_source_error"}
