"""Tests for the label.

The label decides what the model learns to rank, so a mistake here is invisible
in every metric downstream -- the model will faithfully learn the wrong thing and
report a good AUC for it. Milestone 3 feedback asked for these by name.

Each test below pins a claim the code's own docstrings make. Several pin a bug
that was actually shipped once; those say so.
"""

import pandas as pd
import pytest


# --------------------------------------------------------------------------
# regional_bar: where the bar sits
# --------------------------------------------------------------------------

def test_the_bar_ignores_ventures_that_did_nothing(mod):
    """Zeros must not set the bar.

    Including them drags it to zero in any region where most ventures raise
    nothing -- which is most regions -- and then everybody clears.
    """
    amounts = pd.Series([0, 0, 0, 0, 100, 200, 300, 400])
    region = pd.Series(["A"] * 8)

    cleared = mod.regional_bar(amounts, region, 0.75)

    # Bar from the positives alone is 325, so only 400 clears.
    assert list(cleared) == [False] * 4 + [False, False, False, True]


def test_a_region_where_nobody_did_the_thing_has_no_bar_to_clear(mod):
    amounts = pd.Series([0.0, 0.0, 0.0])
    region = pd.Series(["Quiet"] * 3)

    assert not mod.regional_bar(amounts, region, 0.75).any()


def test_each_region_is_judged_against_itself(mod):
    """The whole point of a regional bar: 40 can beat 300.

    A global bar would rank every venture in the poorer region last, which is
    the failure this replaced.
    """
    amounts = pd.Series([100, 200, 300, 400, 10, 20, 30, 40])
    region = pd.Series(["Rich"] * 4 + ["Poor"] * 4)

    cleared = mod.regional_bar(amounts, region, 0.75)

    assert cleared.iloc[7]      # 40, top of its own region
    assert not cleared.iloc[6]  # 30, same region, below the bar
    assert not cleared.iloc[2]  # 300, far larger, but ordinary where it is


def test_the_bar_never_falls_below_one(mod):
    """Otherwise a region of rounding errors would all 'clear' their bar."""
    amounts = pd.Series([0.1, 0.2, 0.5])
    region = pd.Series(["Tiny"] * 3)

    assert not mod.regional_bar(amounts, region, 0.75).any()


# --------------------------------------------------------------------------
# build_label: who can be labelled at all
# --------------------------------------------------------------------------

def test_only_ventures_that_answered_the_follow_up_are_labelled(mod, frame):
    df = frame([
        {"fu1fins_revenues_m1": 2000.0},
        {"fu1fins_revenues_m1": None},
        {"fins_revenues_m1": None},
    ])

    assert len(mod.build_label(df)) == 1


def test_unsure_is_dropped_not_scored_zero(mod, frame):
    """"Unsure" is not evidence of failure.

    Scoring these 0 would teach the model that not knowing your own margin is a
    sign of a bad venture.
    """
    df = frame([
        {"fu1fins_profit_m1": "Unsure"},
        {"fu1fins_profit_m1": "6% - 10%"},
    ])

    out = mod.build_label(df)

    assert len(out) == 1
    assert out["fu1fins_profit_m1"].iloc[0] == "6% - 10%"


@pytest.mark.xfail(
    reason="PROFIT_UNKNOWN still carries the string 'nan', which was how pandas 2 "
           "rendered a blank cell. On pandas 3 astype(str) leaves NaN as NaN, so a "
           "blank margin is no longer caught and the venture is scored instead of "
           "dropped. Fixing it changes the training set, so it is a decision rather "
           "than a typo. Tracked in the Milestone 4 notes.",
    strict=True,
)
def test_a_blank_margin_is_dropped_too(mod, frame):
    """The docstring says "Unsure" or blank. Blank is not currently handled."""
    df = frame([
        # What pd.read_excel gives for an empty margin cell.
        {"fu1fins_profit_m1": float("nan")},
        {"fu1fins_profit_m1": "6% - 10%"},
    ])

    assert len(mod.build_label(df)) == 1


# --------------------------------------------------------------------------
# build_label: one route is enough
# --------------------------------------------------------------------------

def test_jobs_alone_is_enough(mod, frame):
    df = frame([
        {"fu1fins_ft_employees_m1": 5.0 + mod.JOBS_ADDED_BAR},
        {"fu1fins_ft_employees_m1": 5.0},
    ])

    assert list(mod.build_label(df)["label"]) == [1, 0]


def test_the_jobs_bar_is_exclusive_below_it(mod, frame):
    df = frame([{"fu1fins_ft_employees_m1": 5.0 + mod.JOBS_ADDED_BAR - 1}])

    assert list(mod.build_label(df)["label"]) == [0]


def test_funding_alone_is_enough(mod, frame):
    df = frame([
        {"fu1inv_philan_m1": 500_000.0},
        {"fu1inv_philan_m1": 1_000.0},
    ])

    assert list(mod.build_label(df)["label"]) == [1, 0]


def test_the_founders_own_money_is_not_funding(mod, frame):
    """Outside capital only -- own money is not someone else deciding you are
    worth it. A column that is not one of the three follow-on columns must not
    fire the funding route."""
    df = frame([{"fu1inv_ownmoney_m1": 500_000.0}, {"fu1inv_ownmoney_m1": 0.0}])

    assert list(mod.build_label(df)["label"]) == [0, 0]


# --------------------------------------------------------------------------
# The bug this label was written to fix
# --------------------------------------------------------------------------

def test_revenue_is_measured_in_dollars_gained_not_multiples(mod, frame):
    """The shipped bug, pinned.

    The old label counted revenue that at least *doubled*. Doubling $1,200 is
    easy and doubling $320,000 is not, so it quietly rewarded being small: a
    $1,200 hand-weaving business scored 70 while a $320k clinic-software venture
    with 41 paying customers scored 49.

    Measured in dollars gained, that inverts back. If this test ever fails
    because the small venture clears, the old bug is back.
    """
    df = frame([
        # Doubles its revenue, gains $1,200.
        {"fins_revenues_m1": 1_200.0, "fu1fins_revenues_m1": 2_400.0},
        # Grows 1.25x, gains $80,000.
        {"fins_revenues_m1": 320_000.0, "fu1fins_revenues_m1": 400_000.0},
    ])

    labels = list(mod.build_label(df)["label"])

    assert labels == [0, 1], "the small doubling venture must not outrank the large one"


def test_a_nonprofit_is_not_exempt_from_the_bar(mod, frame):
    """The earlier bug, also pinned.

    `sustained` once read `profitable OR nonprofit`, so any venture answering
    "Not applicable (we are a nonprofit)" cleared by construction -- a 12-point
    advantage that was entirely the waiver. A nonprofit now clears by raising
    philanthropic funding, like everyone else clears by doing something.
    """
    df = frame([
        {"info_legal_status": "Nonprofit",
         "fu1fins_profit_m1": "Not applicable (we are a nonprofit)"},
        {"info_legal_status": "Nonprofit",
         "fu1fins_profit_m1": "Not applicable (we are a nonprofit)",
         "fu1inv_philan_m1": 500_000.0},
        {"info_legal_status": "Nonprofit",
         "fu1fins_profit_m1": "Not applicable (we are a nonprofit)",
         "fu1inv_philan_m1": 1_000.0},
    ])

    labels = list(mod.build_label(df)["label"])

    assert labels[0] == 0, "a nonprofit that did nothing must not clear by being a nonprofit"
    assert labels[1] == 1, "a nonprofit clears by raising philanthropic funding"


# --------------------------------------------------------------------------
# Configuration
# --------------------------------------------------------------------------

def test_a_route_that_does_not_exist_stops_the_run(mod, frame, monkeypatch):
    """A typo in LABEL_ROUTES must not silently produce a label from fewer
    routes than the author thinks."""
    monkeypatch.setattr(mod, "LABEL_ROUTES", ("funding", "revnue"))

    with pytest.raises(SystemExit):
        mod.build_label(frame([{}]))


def test_dropping_a_route_drops_the_ventures_it_carried(mod, frame, monkeypatch):
    """LABEL_ROUTES is documented as a knob: "drop one to see what it was
    carrying". This checks the knob is actually wired to the label."""
    rows = [{"fu1fins_ft_employees_m1": 5.0 + mod.JOBS_ADDED_BAR}]

    assert list(mod.build_label(frame(rows))["label"]) == [1]

    monkeypatch.setattr(mod, "LABEL_ROUTES", ("funding", "revenue"))
    assert list(mod.build_label(frame(rows))["label"]) == [0]
