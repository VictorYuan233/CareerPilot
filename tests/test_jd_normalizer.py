"""Conservative job-description requirement extraction tests."""

from careerpilot.tools.jd_normalizer import normalize_job_requirements


def test_extracts_only_recognized_facts_from_explicit_required_section():
    requirements, complete = normalize_job_requirements(
        "Minimum Qualifications:\nPython programming\nSQL\nAt least 2 years of experience"
    )
    assert complete is True
    assert {item.fact_key for item in requirements} == {
        "skill.python", "skill.sql", "experience.professional_years",
    }
    years = next(item for item in requirements if item.category == "experience_years")
    assert years.operator == "gte"
    assert years.expected == 2


def test_unknown_requirement_keeps_section_incomplete():
    requirements, complete = normalize_job_requirements(
        "Required Qualifications:\nPython\nBachelor's degree in Computer Science"
    )
    assert [item.fact_key for item in requirements] == ["skill.python"]
    assert complete is False


def test_optional_skills_are_not_promoted_to_mandatory_requirements():
    requirements, complete = normalize_job_requirements(
        "Requirements:\nPython\nPreferred: Kubernetes is a plus"
    )
    assert [item.fact_key for item in requirements] == ["skill.python"]
    assert complete is True


def test_mandatory_sentence_can_be_extracted_but_does_not_claim_full_coverage():
    requirements, complete = normalize_job_requirements(
        "Candidates must have Python and SQL experience. The role also involves teamwork."
    )
    assert {item.fact_key for item in requirements} == {"skill.python", "skill.sql"}
    assert complete is False


def test_unstructured_description_does_not_invent_hard_requirements():
    requirements, complete = normalize_job_requirements(
        "You will use Python to build tools. SQL knowledge is helpful."
    )
    assert requirements == []
    assert complete is False


def test_repeated_skill_mentions_are_deduplicated():
    requirements, complete = normalize_job_requirements(
        "Minimum Requirements:\nPython\nPython programming experience"
    )
    assert complete is True
    assert [item.fact_key for item in requirements] == ["skill.python"]


def test_not_required_or_optional_skills_are_not_extracted():
    requirements, complete = normalize_job_requirements(
        "Requirements:\nPython is not required\nSQL is optional"
    )
    assert requirements == []
    assert complete is True


def test_additional_mandatory_sentence_outside_section_keeps_listing_incomplete():
    requirements, complete = normalize_job_requirements(
        "Requirements:\nPython\nCandidates must have a valid professional licence."
    )
    assert [item.fact_key for item in requirements] == ["skill.python"]
    assert complete is False


def test_incomplete_earlier_section_is_not_overwritten_by_later_section():
    requirements, complete = normalize_job_requirements(
        "Minimum Qualifications:\nPython\nBachelor's degree required\n"
        "Required Skills:\nSQL"
    )
    assert {item.fact_key for item in requirements} == {"skill.python", "skill.sql"}
    assert complete is False


def test_supports_plus_years_but_does_not_round_more_than_down_to_gte():
    requirements, complete = normalize_job_requirements(
        "Minimum Qualifications:\n2+ years of professional experience"
    )
    assert complete is True
    assert requirements[0].operator == "gte"
    assert requirements[0].expected == 2

    requirements, complete = normalize_job_requirements(
        "Minimum Qualifications:\nMore than 2 years of professional experience"
    )
    assert requirements == []
    assert complete is False


def test_mixed_supported_skill_and_unsupported_condition_is_incomplete():
    requirements, complete = normalize_job_requirements(
        "Minimum Qualifications:\nPython programming and excellent communication skills"
    )
    assert [item.fact_key for item in requirements] == ["skill.python"]
    assert complete is False



def test_maximum_experience_is_normalized_as_upper_bound():
    requirements, complete = normalize_job_requirements(
        "Minimum Qualifications:\nNo more than 3 years of experience"
    )
    assert complete is True
    assert requirements[0].operator == "lte"
    assert requirements[0].expected == 3


def test_mandatory_clause_survives_optional_clause_on_same_line():
    requirements, complete = normalize_job_requirements(
        "Requirements:\nPython required; SQL preferred"
    )
    assert [item.fact_key for item in requirements] == ["skill.python"]
    assert complete is True


def test_alternative_requirements_are_not_treated_as_all_mandatory():
    requirements, complete = normalize_job_requirements(
        "Minimum Qualifications:\nPython or SQL"
    )
    assert requirements == []
    assert complete is False
