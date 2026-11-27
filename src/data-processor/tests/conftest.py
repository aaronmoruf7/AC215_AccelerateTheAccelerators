"""Fixtures for the data-processor tests.

Nothing here reads the GALI spreadsheet. The real file is licensed, 27MB and in
a bucket, so a test that needed it could not run in CI and would teach people to
skip it. Every test builds the few columns it is actually about.
"""

import sys
from pathlib import Path

import pandas as pd
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import process  # noqa: E402


# A margin that is neither "Unsure" nor blank, so rows survive the unknown-margin
# drop unless a test is specifically about that drop.
KNOWN_MARGIN = "6% - 10%"


@pytest.fixture
def frame():
    """Build a labellable frame from only the columns under test.

    Every column `build_label` touches is given a harmless default, so a test
    states just the values it cares about and nothing else can fire a route by
    accident.
    """

    def build(rows):
        defaults = {
            "fins_revenues_m1": 1000.0,
            "fu1fins_revenues_m1": 1000.0,
            "fu1fins_profit_m1": KNOWN_MARGIN,
            "program_region": "East Africa",
            "info_legal_status": "For-profit company",
            "fu1inv_outequity_m1": 0.0,
            "fu1inv_totaldebt_m1": 0.0,
            "fu1inv_philan_m1": 0.0,
            "fins_ft_employees_m1": 5.0,
            "fu1fins_ft_employees_m1": 5.0,
        }
        return pd.DataFrame([{**defaults, **row} for row in rows])

    return build


@pytest.fixture
def mod():
    return process
