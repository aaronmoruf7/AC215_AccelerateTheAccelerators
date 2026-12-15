"""Tests for the steps around the label: loading, feature selection, outlier
capping, the year split, and the end-to-end run.

These are mostly mechanical, but two of them encode a claim worth pinning:
nothing recorded at follow-up may reach the features (that would leak the
answer), and the split is by year, not at random.
"""

import pandas as pd
import pytest


# --------------------------------------------------------------------------
# load
# --------------------------------------------------------------------------

def test_load_stops_when_the_input_is_missing(mod, tmp_path):
    with pytest.raises(SystemExit, match="input not found"):
        mod.load(tmp_path / "absent.xlsx")


def test_load_reads_the_data_sheet(mod, tmp_path, monkeypatch):
    path = tmp_path / "gali.xlsx"
    path.touch()
    seen = {}

    def fake_read_excel(p, sheet_name):
        seen["sheet"] = sheet_name
        return pd.DataFrame({"a": [1, 2]})

    monkeypatch.setattr(mod.pd, "read_excel", fake_read_excel)
    assert len(mod.load(path)) == 2
    assert seen["sheet"] == "Data"


# --------------------------------------------------------------------------
# select_features: nothing from the future
# --------------------------------------------------------------------------

def test_follow_up_columns_never_reach_the_features(mod):
    df = pd.DataFrame({
        "fins_revenues_m1": [1.0],
        "fu1fins_revenues_m1": [2.0],
        "fu2anything": [3.0],
        "fu4anything": [4.0],
        "label": [1],
        "application_year": [2016],
    })
    kept = mod.select_features(df).columns
    assert not [c for c in kept if c.startswith(("fu1", "fu2", "fu3", "fu4"))]
    assert {"fins_revenues_m1", "label", "application_year"} <= set(kept)


def test_identifiers_and_programme_columns_are_dropped(mod):
    cols = {mod.DROP_IDENTIFIERS[0]: [1], mod.DROP_PROGRAMME[0]: [1],
            "keep_me": [1], "label": [0], "application_year": [2016]}
    kept = mod.select_features(pd.DataFrame(cols)).columns
    assert mod.DROP_IDENTIFIERS[0] not in kept
    assert mod.DROP_PROGRAMME[0] not in kept
    assert "keep_me" in kept


# --------------------------------------------------------------------------
# cap_outliers
# --------------------------------------------------------------------------

def test_extreme_values_are_capped_not_deleted(mod):
    df = pd.DataFrame({"employees": list(range(1, 100)) + [18_000_000]})
    out = mod.cap_outliers(df, quantile=0.99)
    assert len(out) == 100
    assert out["employees"].max() < 18_000_000


def test_label_and_year_are_never_capped(mod):
    df = pd.DataFrame({"label": [0] * 99 + [1], "application_year": [2000] * 99 + [3000]})
    out = mod.cap_outliers(df, quantile=0.5)
    assert out["label"].max() == 1
    assert out["application_year"].max() == 3000


def test_a_column_with_no_positive_limit_is_left_alone(mod):
    df = pd.DataFrame({"debt": [-5.0, -3.0, 0.0, 0.0]})
    out = mod.cap_outliers(df, quantile=0.5)
    assert list(out["debt"]) == [-5.0, -3.0, 0.0, 0.0]


def test_cap_outliers_does_not_mutate_its_input(mod):
    df = pd.DataFrame({"x": list(range(100)) + [10_000]})
    mod.cap_outliers(df)
    assert df["x"].max() == 10_000


# --------------------------------------------------------------------------
# split: by year, not at random
# --------------------------------------------------------------------------

def test_split_trains_on_older_years_and_tests_on_newer(mod):
    y = mod.TRAIN_THROUGH_YEAR
    df = pd.DataFrame({"application_year": [y - 1, y, y + 1, y + 2], "label": [0, 1, 0, 1]})
    train, test = mod.split(df)
    assert (train["application_year"] <= y).all()
    assert (test["application_year"] > y).all()
    assert len(train) + len(test) == 4


# --------------------------------------------------------------------------
# build_label diagnostics: the revenue-size gap is reported
# --------------------------------------------------------------------------

def test_the_revenue_size_gap_is_printed(mod, frame, capsys):
    rows = [{"fins_revenues_m1": 500.0, "fu1fins_revenues_m1": 500.0}] * 40 \
         + [{"fins_revenues_m1": 300_000.0, "fu1fins_revenues_m1": 300_000.0}] * 40
    mod.build_label(frame(rows))
    out = capsys.readouterr().out
    assert "gap by revenue size" in out


# --------------------------------------------------------------------------
# main: end to end on a synthetic sheet
# --------------------------------------------------------------------------

def test_main_writes_train_and_test_parquet(mod, frame, tmp_path, monkeypatch):
    y = mod.TRAIN_THROUGH_YEAR
    df = frame([{"application_year": y}, {"application_year": y + 1}])
    monkeypatch.setattr(mod, "load", lambda path: df)
    monkeypatch.setattr(mod, "OUTPUT_DIR", tmp_path / "out")
    written = []
    monkeypatch.setattr(pd.DataFrame, "to_parquet",
                        lambda self, path, index=False: written.append((path.name, len(self))))

    mod.main()

    assert written == [("train.parquet", 1), ("test.parquet", 1)]
