"""Member 2 · Greenhouse normalization, replay and failure handling tests."""

import json
from pathlib import Path

import pytest

from careerpilot.tools.job_search import JobSearchError, html_to_text, search_greenhouse


def api_job(job_id=101, **updates):
    row = {
        "id": job_id,
        "title": "Machine Learning Intern",
        "absolute_url": f"https://boards.greenhouse.io/acme/jobs/{job_id}",
        "location": {"name": "Singapore"},
        "content": "<p>Build <strong>Python</strong> tools &amp; models.</p><ul><li>Work with data</li></ul>",
    }
    row.update(updates)
    return row


def write_fixture(tmp_path: Path, boards: dict) -> Path:
    path = tmp_path / "greenhouse.json"
    path.write_text(json.dumps({"boards": boards}), encoding="utf-8")
    return path


def test_replay_normalizes_job_without_network_and_marks_requirements_incomplete(tmp_path):
    fixture = write_fixture(tmp_path, {"acme": {"jobs": [api_job()]}})
    jobs, issues = search_greenhouse(
        {"Acme Ltd": "acme"}, mode="replay", fixture_path=fixture,
        http_get=lambda *_: pytest.fail("Replay must not access the network."),
    )
    assert issues == []
    assert len(jobs) == 1
    job = jobs[0]
    assert job.job_id == "gh:acme:101"
    assert job.company == "Acme Ltd"
    assert job.title == "Machine Learning Intern"
    assert job.location == "Singapore"
    assert "Python" in job.description
    assert "&" in job.description
    assert job.source_url.endswith("/101")
    assert job.status == "open"
    assert job.requirements == []
    assert job.requirements_complete is False


def test_html_to_text_removes_tags_decodes_entities_and_keeps_readable_lines():
    assert html_to_text("<h2>Role</h2><p>Python &amp; SQL</p><ul><li>Build tools</li></ul>") == (
        "Role\nPython & SQL\nBuild tools"
    )
    assert html_to_text("<p>Visible</p><script>ignore this secret</script><style>hidden</style>") == "Visible"


@pytest.mark.parametrize("changes", [
    {"id": None},
    {"title": ""},
    {"absolute_url": ""},
    {"absolute_url": "javascript:alert(1)"},
])
def test_malformed_jobs_are_skipped(changes, tmp_path):
    fixture = write_fixture(tmp_path, {"acme": {"jobs": [api_job(**changes), api_job(102)]}})
    jobs, issues = search_greenhouse({"Acme": "acme"}, fixture_path=fixture)
    assert [job.job_id for job in jobs] == ["gh:acme:102"]
    assert issues == []


def test_empty_board_is_a_successful_empty_result(tmp_path):
    fixture = write_fixture(tmp_path, {"acme": {"jobs": []}})
    jobs, issues = search_greenhouse({"Acme": "acme"}, fixture_path=fixture)
    assert jobs == []
    assert issues == []


def test_missing_or_invalid_fixture_is_reported(tmp_path):
    with pytest.raises(JobSearchError, match="fixture_not_found"):
        search_greenhouse({"Acme": "acme"}, fixture_path=tmp_path / "missing.json")
    bad = tmp_path / "bad.json"
    bad.write_text("not json", encoding="utf-8")
    with pytest.raises(JobSearchError, match="fixture_unreadable"):
        search_greenhouse({"Acme": "acme"}, fixture_path=bad)
    with pytest.raises(JobSearchError, match="fixture_path_required"):
        search_greenhouse({"Acme": "acme"})


def test_fixture_board_missing_is_reported_without_crashing(tmp_path):
    fixture = write_fixture(tmp_path, {})
    jobs, issues = search_greenhouse({"Acme": "acme"}, fixture_path=fixture)
    assert jobs == []
    assert issues == [{"board": "acme", "error": "fixture_board_missing_or_invalid"}]


def test_live_request_uses_public_endpoint_and_normalizes_bytes():
    seen = []

    def fake_get(url, timeout):
        seen.append((url, timeout))
        return json.dumps({"jobs": [api_job()]}).encode("utf-8")

    jobs, issues = search_greenhouse(
        {"Acme": "acme"}, mode="live", http_get=fake_get, timeout=3,
    )
    assert len(jobs) == 1
    assert issues == []
    assert seen == [(
        "https://boards-api.greenhouse.io/v1/boards/acme/jobs?content=true", 3,
    )]


def test_timeout_and_non_json_response_are_isolated_per_board():
    def fake_get(url, timeout):
        if "/slow/" in url:
            raise TimeoutError()
        return b"{bad json"

    jobs, issues = search_greenhouse(
        {"Slow Co": "slow", "Bad Co": "bad"}, mode="live", http_get=fake_get,
    )
    assert jobs == []
    assert issues == [
        {"board": "slow", "error": "timeout"},
        {"board": "bad", "error": "invalid_json"},
    ]


def test_one_failed_board_does_not_erase_successful_board_results(tmp_path):
    fixture = write_fixture(tmp_path, {"good": {"jobs": [api_job()]}})
    jobs, issues = search_greenhouse(
        {"Good Co": "good", "Missing Co": "missing"}, fixture_path=fixture,
    )
    assert len(jobs) == 1
    assert jobs[0].company == "Good Co"
    assert issues == [{"board": "missing", "error": "fixture_board_missing_or_invalid"}]


def test_limit_is_applied_per_board_and_duplicate_ids_are_removed(tmp_path):
    fixture = write_fixture(tmp_path, {
        "acme": {"jobs": [api_job(1), api_job(2), api_job(3)]},
        "other": {"jobs": [api_job(1)]},
    })
    jobs, issues = search_greenhouse(
        {"Acme": "acme", "Other": "other"}, fixture_path=fixture, limit=2,
    )
    assert [job.job_id for job in jobs] == ["gh:acme:1", "gh:acme:2", "gh:other:1"]
    assert issues == []


def test_invalid_mode_and_limits_are_rejected(tmp_path):
    fixture = write_fixture(tmp_path, {})
    with pytest.raises(ValueError, match="mode"):
        search_greenhouse({}, mode="other", fixture_path=fixture)
    with pytest.raises(ValueError, match="limit"):
        search_greenhouse({}, fixture_path=fixture, limit=0)


def test_http_error_and_unexpected_api_shape_are_reported_per_board():
    import urllib.error

    def fake_get(url, timeout):
        if "/boards/closed/" in url:
            raise urllib.error.HTTPError(url, 503, "Unavailable", {}, None)
        return json.dumps({"unexpected": []}).encode("utf-8")

    jobs, issues = search_greenhouse(
        {"Closed Co": "closed", "Changed API": "changed"},
        mode="live",
        http_get=fake_get,
    )
    assert jobs == []
    assert issues == [
        {"board": "closed", "error": "http_status_503"},
        {"board": "changed", "error": "invalid_api_shape"},
    ]



def test_greenhouse_normalizes_explicit_required_section(tmp_path):
    fixture = write_fixture(tmp_path, {"acme": {"jobs": [api_job(content=(
        "<h2>Minimum Qualifications</h2>"
        "<ul><li>Python programming</li><li>SQL</li>"
        "<li>At least 2 years of experience</li></ul>"
    ))]}})
    jobs, issues = search_greenhouse({"Acme": "acme"}, fixture_path=fixture)
    assert issues == []
    assert len(jobs) == 1
    assert jobs[0].requirements_complete is True
    assert {item.fact_key for item in jobs[0].requirements} == {
        "skill.python", "skill.sql", "experience.professional_years",
    }


def test_greenhouse_keeps_unrecognized_mandatory_items_incomplete(tmp_path):
    fixture = write_fixture(tmp_path, {"acme": {"jobs": [api_job(content=(
        "<h2>Required Qualifications</h2>"
        "<ul><li>Python</li><li>Bachelor's degree in Computer Science</li></ul>"
    ))]}})
    jobs, issues = search_greenhouse({"Acme": "acme"}, fixture_path=fixture)
    assert issues == []
    assert jobs[0].requirements_complete is False
    assert [item.fact_key for item in jobs[0].requirements] == ["skill.python"]



def test_invalid_board_token_is_rejected_without_request():
    called = []

    def fake_get(url, timeout):
        called.append(url)
        return b'{"jobs": []}'

    jobs, issues = search_greenhouse(
        {"Bad": "../attacker"}, mode="live", http_get=fake_get,
    )
    assert jobs == []
    assert called == []
    assert issues == [{"board": "../attacker", "error": "invalid_board_token"}]


def test_non_https_application_urls_are_rejected(tmp_path):
    fixture = write_fixture(tmp_path, {"acme": {"jobs": [
        api_job(101, absolute_url="http://boards.greenhouse.io/acme/jobs/101"),
        api_job(102, absolute_url="https://attacker.example/jobs/102"),
        api_job(103),
    ]}})
    jobs, issues = search_greenhouse({"Acme": "acme"}, fixture_path=fixture)
    assert issues == []
    assert [job.job_id for job in jobs] == ["gh:acme:103"]


def test_bundled_synthetic_greenhouse_fixture_demonstrates_jd_normalization():
    from pathlib import Path

    fixture = Path(__file__).resolve().parents[1] / "data" / "sample_jobs" / "greenhouse_replay.json"
    jobs, issues = search_greenhouse(
        {"Example Company": "sample-board"},
        fixture_path=fixture,
    )
    assert issues == []
    assert jobs[0].requirements_complete is True
    assert {item.fact_key for item in jobs[0].requirements} == {"skill.python", "skill.sql"}
