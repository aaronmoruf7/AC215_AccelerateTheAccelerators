"""Fixtures for the model-training tests.

Nothing here reads the GALI spreadsheet or a parquet from `data/processed`. The
real data is licensed and lives in a bucket, so a test that needed it could not
run in CI and would teach people to skip it. Every test builds the few columns
it is actually about.
"""

import sys
from pathlib import Path

import pandas as pd
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import train


@pytest.fixture
def mod():
    return train


@pytest.fixture
def frame():
    """Build a small labelled frame.

    `score` falls as the row index rises and the label does the same, so the
    label is perfectly predictable from one column. A model fitted on it has a
    known answer, which lets the metric tests assert an exact number instead of
    a range.

    `form_fields=True` fills in every column the `form` variant keeps, so the
    variants that pass `keep=FORM_FIELDS` can run.
    """

    def build(n=60, years=(2015, 2016, 2017, 2018), form_fields=False, extra=None):
        rows = []
        for i in range(n):
            label = 1 if i < n // 2 else 0
            row = {
                "label": label,
                "application_year": years[i % len(years)],
                "score": float(n - i),
                "sector": "software" if i % 3 else "agriculture",
                "participated": label,          # leakage: recorded at follow-up
                "accepted_initial": label,      # leakage
                "accepted_final": label,        # leakage
                "fins_profit_m1": "6% - 10%",   # circular
            }
            if form_fields:
                for position, name in enumerate(train.FORM_FIELDS):
                    row.setdefault(
                        name,
                        float(n - i) if position % 2 else ("yes" if label else "no"),
                    )
            row.update(extra or {})
            rows.append(row)
        return pd.DataFrame(rows)

    return build
