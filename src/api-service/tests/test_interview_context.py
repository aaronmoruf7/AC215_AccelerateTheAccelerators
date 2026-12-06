"""Application context contracts, without inference or a frontend."""

import json
from types import SimpleNamespace

import pytest
from interview_context import application_context


def test_context_allowlist_preserves_units_and_does_not_classify_stage():
    row = SimpleNamespace(venture_name='A "quoted" venture', features={
        "info_sector": "Energy", "found_additional_cnt": 0,
        "fins_ft_employees_m1": 4, "fins_pt_employees_m1": 1.5,
        "fins_revenues_m1": 900000, "found_name2_education": "PhD",
        "score": 99, "rank": 1, "model_version": "SECRET_RANKER",
        "unrecognized_future_field": "DO_NOT_FORWARD",
    })
    context = application_context(row)
    assert context["stage"] == "" and context["sector"] == "Energy"
    assert json.dumps(row.venture_name) in context["team_context"]
    assert "prior calendar year): 1.5" in context["team_context"]
    assert "application): 0" in context["team_context"]
    for value in ("900000", "PhD", "SECRET_RANKER", "DO_NOT_FORWARD"):
        assert value not in str(context)


@pytest.mark.parametrize("features", [{}, {"info_sector": None}])
def test_missing_explicit_context_remains_unknown(features):
    got = application_context(SimpleNamespace(venture_name="Example", features=features))
    assert got["sector"] == got["stage"] == ""
    assert "fins_ft_employees_m1" not in got["team_context"]
