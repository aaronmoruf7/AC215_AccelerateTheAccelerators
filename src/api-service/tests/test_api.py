"""Tests for the application API.

What these check: the wiring holds. A valid application comes back with a score
in range and the name of the model that produced it; bad input is refused; the
queue comes back in rank order; the model is handed exactly the columns it was
fitted on and never the founder's written answers.

What they deliberately do not check: whether a score is any good. The stand-in
returns a fixed probability, so asserting a particular score would be asserting
something about the stand-in. Answer quality is measured offline against a real
model -- see the ablation in src/model-training.
"""

import pytest


def test_health_reports_the_loaded_model(client):
    body = client.get("/health").json()
    assert body["status"] == "ok"
    assert body["model_loaded"] is True
    assert body["model_variant"] == "stand-in"


def test_submitting_returns_a_score_and_the_model_that_gave_it(client, application):
    response = client.post("/applications", json=application)
    assert response.status_code == 201

    body = response.json()
    assert 0 <= body["score"] <= 100, "a score out of 100 is what the queue shows"
    assert body["model_version"] == "stand-in", (
        "a reviewer asking why a venture ranked where it did starts with which model answered"
    )
    assert body["venture_name"] == application["venture_name"]
    assert body["id"]


def test_the_model_never_sees_the_written_answers(client, application):
    """The stand-in asserts its own columns, so a leak fails inside predict_proba.

    This is the split the schema is built around: the ranking model reads the
    structured fields, the interview reads the words.
    """
    assert client.post("/applications", json=application).status_code == 201

    stored = client.get(f"/applications/{client.post('/applications', json=application).json()['id']}")
    body = stored.json()
    assert "what_you_make" in body["answers"], "the answers are kept"
    assert not any(k in body["features"] for k in body["answers"]), "but not as model inputs"


@pytest.mark.parametrize(
    "field, bad_value, why",
    [
        ("info_legal_status", "Sole trader", "not one of the four GALI options"),
        ("info_sector", "Crypto", "not one of the sixteen GALI sectors"),
        ("fins_revenues_m1", -5000.0, "revenue cannot be negative"),
        ("fins_ft_employees_m1", -1, "headcount cannot be negative"),
        ("info_has_website", 2, "it is a yes/no coded 0 or 1"),
        ("venture_name", "", "a venture has a name"),
        ("fins_profit_m1", "40%", "not one of the nine ROI bands"),
    ],
)
def test_bad_input_is_refused(client, application, field, bad_value, why):
    application[field] = bad_value
    assert client.post("/applications", json=application).status_code == 422, why


def test_a_missing_required_field_is_refused(client, application):
    del application["info_sector"]
    assert client.post("/applications", json=application).status_code == 422


def test_an_out_of_range_benefit_ranking_is_refused(client, application):
    application["accel_benefits"]["mentorship"] = 9   # the ranking is 1 to 7
    assert client.post("/applications", json=application).status_code == 422


def test_optional_fields_may_be_absent(client, application):
    """A third of training rows have no target margin, so the form cannot demand one."""
    application["info_target_margin"] = None
    application["fins_profit_m1"] = None
    application["found_name2_education"] = None
    assert client.post("/applications", json=application).status_code == 201


def test_the_queue_is_ranked_and_respects_the_reviewers_limit(client, application, stand_in):
    """The reviewer sets the limit from the cohort capacity, highest score first."""
    for i, probability in enumerate([0.9, 0.1, 0.5]):
        stand_in.model.probability = probability
        application["venture_name"] = f"venture-{i}"
        assert client.post("/applications", json=application).status_code == 201

    rows = client.get("/applications", params={"limit": 2}).json()
    assert len(rows) == 2, "the reviewer asked for two"
    assert [r["rank"] for r in rows] == [1, 2]
    assert rows[0]["score"] >= rows[1]["score"], "highest first"
    assert rows[0]["venture_name"] == "venture-0"


def test_the_reviewer_can_scroll_past_their_own_cutoff(client, application, stand_in):
    for i in range(3):
        application["venture_name"] = f"venture-{i}"
        client.post("/applications", json=application)
    assert len(client.get("/applications", params={"limit": 50}).json()) == 3


def test_an_unknown_application_is_a_404(client):
    assert client.get("/applications/not-a-real-id").status_code == 404


def test_the_service_refuses_to_guess_when_no_model_is_loaded(client, application):
    """A deployment problem has to be a readable error, not a made-up score."""
    import api
    api.state["scorer"] = None
    api.state["scorer_error"] = "model file not found"
    assert client.post("/applications", json=application).status_code == 503
