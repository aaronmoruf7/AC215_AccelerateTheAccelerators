"""Budget dials settable by environment variable, so tuning needs no rebuild.

The runtime YAML is baked into the image, so every experiment with the call
budget used to cost a container build. That is the wrong price for finding out
whether a rate limit tolerates three review calls instead of eight, which is
the question that decides whether a live interview finishes on a free tier.

Nothing here contacts a model.
"""

import pytest
from interviewer.configuration import Configuration


@pytest.fixture
def google(monkeypatch):
    monkeypatch.setenv("INTERVIEWER_LLM_PROVIDER", "google_vertex")
    monkeypatch.setenv("GOOGLE_CLOUD_PROJECT", "test-course-project")
    return monkeypatch


def test_the_yaml_values_apply_when_nothing_is_set(google):
    """The committed defaults are the baseline; overrides are opt-in only."""
    r = Configuration().runtime
    assert r["investigation_max_calls"] == 14
    assert r["investigation_review_batch_size"] == 32
    assert r["investigation_max_repairs"] == 1


@pytest.mark.parametrize(
    "variable,key,value",
    [
        ("INTERVIEWER_MAX_CALLS", "investigation_max_calls", 9),
        ("INTERVIEWER_REVIEW_BATCH_SIZE", "investigation_review_batch_size", 16),
        ("INTERVIEWER_MAX_REPAIRS", "investigation_max_repairs", 0),
        ("INTERVIEWER_MAX_RESEARCH", "investigation_max_research", 1),
        ("INTERVIEWER_MAX_RETRIEVAL", "investigation_max_retrieval", 1),
        ("INTERVIEWER_MAX_REFINEMENTS", "investigation_max_refinements", 1),
        ("INTERVIEWER_MAX_OUTPUT_TOKENS", "max_output_tokens", 12000),
        ("INTERVIEWER_TIMEOUT_SECONDS", "timeout_seconds", 120),
    ],
)
def test_each_dial_can_be_turned_without_a_rebuild(google, variable, key, value):
    google.setenv(variable, str(value))
    assert Configuration().runtime[key] == value


def test_an_empty_variable_is_ignored_rather_than_read_as_zero(google):
    """An unset variable in a Kubernetes manifest arrives as "", not absent."""
    google.setenv("INTERVIEWER_MAX_CALLS", "")
    assert Configuration().runtime["investigation_max_calls"] == 14


def test_a_typo_refuses_to_start_and_names_the_variable(google):
    """Silently ignoring a misspelt budget would be worse than not starting."""
    google.setenv("INTERVIEWER_MAX_CALLS", "eight")
    with pytest.raises(ValueError, match="INTERVIEWER_MAX_CALLS must be an integer"):
        Configuration()


def test_an_out_of_range_value_still_hits_the_field_bounds(google):
    """Overrides bypass the YAML, not the validation. The field allows 6..40."""
    google.setenv("INTERVIEWER_MAX_CALLS", "99")
    with pytest.raises(ValueError):
        Configuration()


def test_the_model_is_switchable_too_and_covers_all_three_slots(google):
    """Trying a cheaper model is the other half of fitting inside a free tier."""
    google.setenv("GEMINI_MODEL", "gemini-3.1-flash-lite")
    r = Configuration().runtime
    assert r["updater_model"] == r["planner_model"] == r["summarizer_model"] == "gemini-3.1-flash-lite"
