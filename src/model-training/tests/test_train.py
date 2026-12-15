"""Tests for the training steps: feature selection, category alignment, the
metrics, provenance, and a full run.

Two of these pin claims the model's credibility rests on. Nothing recorded at
follow-up may reach the features, because `participated`, `accepted_initial`
and `accepted_final` are known only after the outcome they predict. And a
category seen only at test time must become missing rather than silently
shifting the encoding of a category the model did learn.
"""

import json

import pandas as pd
import pytest

# --------------------------------------------------------------------------
# prepare
# --------------------------------------------------------------------------

def test_prepare_never_lets_follow_up_columns_reach_the_features(mod, frame):
    X, _ = mod.prepare(frame())
    for leaked in mod.LEAKAGE:
        assert leaked not in X.columns


def test_prepare_splits_off_the_label_and_the_year(mod, frame):
    X, y = mod.prepare(frame())
    assert mod.LABEL not in X.columns
    assert mod.YEAR not in X.columns
    assert y.name == mod.LABEL
    assert len(y) == 60


def test_prepare_drops_what_the_variant_asks_for(mod, frame):
    X, _ = mod.prepare(frame(), drop=["sector"])
    assert "sector" not in X.columns
    assert "score" in X.columns


def test_prepare_keeps_only_the_named_fields(mod, frame):
    X, _ = mod.prepare(frame(), keep=["score", "sector"])
    assert list(X.columns) == ["score", "sector"]


def test_keep_and_drop_together_remove_the_dropped_field(mod, frame):
    X, _ = mod.prepare(frame(), drop=["sector"], keep=["score", "sector"])
    assert list(X.columns) == ["score"]


def test_prepare_says_which_requested_field_is_missing(mod, frame):
    with pytest.raises(KeyError, match="absent_field"):
        mod.prepare(frame(), keep=["score", "absent_field"])


def test_text_columns_become_categorical(mod, frame):
    X, _ = mod.prepare(frame())
    assert str(X["sector"].dtype) == "category"


# --------------------------------------------------------------------------
# align
# --------------------------------------------------------------------------

def test_align_gives_the_test_set_the_training_categories(mod, frame):
    X_train, _ = mod.prepare(frame())
    X_test, _ = mod.prepare(frame(extra={"sector": "fintech"}))
    aligned = mod.align(X_train, X_test)
    assert list(aligned["sector"].cat.categories) == list(X_train["sector"].cat.categories)


def test_a_category_only_seen_at_test_time_becomes_missing(mod, frame):
    X_train, _ = mod.prepare(frame())
    X_test, _ = mod.prepare(frame(extra={"sector": "fintech"}))
    assert mod.align(X_train, X_test)["sector"].isna().all()


def test_align_puts_the_columns_back_in_training_order(mod, frame):
    X_train, _ = mod.prepare(frame())
    X_test, _ = mod.prepare(frame())
    shuffled = X_test[list(reversed(X_test.columns))]
    assert list(mod.align(X_train, shuffled).columns) == list(X_train.columns)


def test_align_does_not_mutate_what_it_is_given(mod, frame):
    X_train, _ = mod.prepare(frame())
    X_test, _ = mod.prepare(frame(extra={"sector": "fintech"}))
    before = list(X_test["sector"])
    mod.align(X_train, X_test)
    assert list(X_test["sector"]) == before


# --------------------------------------------------------------------------
# metrics
# --------------------------------------------------------------------------

def test_a_separable_problem_scores_a_perfect_auc(mod, frame):
    X, y = mod.prepare(frame(), keep=["score"])
    model = mod.fit(X, y, mod.VARIANTS["baseline"].hyperparameters())
    assert mod.auc(model, X, y) == pytest.approx(1.0)


def test_precision_at_k_reports_the_base_rate_and_every_fraction(mod, frame):
    X, y = mod.prepare(frame(), keep=["score"])
    model = mod.fit(X, y, mod.VARIANTS["baseline"].hyperparameters())
    out = mod.precision_at_k(model, X, y)
    assert out["base_rate"] == pytest.approx(0.5)
    assert set(out["k"]) == {"top_5pct", "top_10pct", "top_20pct", "top_30pct"}


def test_a_perfect_ranker_has_lift_of_one_over_the_base_rate(mod, frame):
    X, y = mod.prepare(frame(), keep=["score"])
    model = mod.fit(X, y, mod.VARIANTS["baseline"].hyperparameters())
    top = mod.precision_at_k(model, X, y)["k"]["top_20pct"]
    assert top["precision"] == pytest.approx(1.0)
    assert top["lift"] == pytest.approx(2.0)   # base rate is 0.5


def test_k_is_never_rounded_down_to_nothing(mod, frame):
    X, y = mod.prepare(frame(n=20), keep=["score"])
    model = mod.fit(X, y, mod.VARIANTS["baseline"].hyperparameters())
    out = mod.precision_at_k(model, X, y, fractions=(0.01,))
    assert out["k"]["top_1pct"]["n"] == 1


# --------------------------------------------------------------------------
# variants
# --------------------------------------------------------------------------

def test_a_variant_overrides_only_the_hyperparameters_it_names(mod):
    v = mod.Variant(name="v", why="because", params={"learning_rate": 0.01})
    params = v.hyperparameters()
    assert params["learning_rate"] == 0.01
    assert params["random_state"] == mod.SEED


def test_the_form_variant_trains_on_the_form_fields_only(mod):
    assert mod.VARIANTS["form"].keep == mod.FORM_FIELDS


# --------------------------------------------------------------------------
# provenance and tracking
# --------------------------------------------------------------------------

def test_provenance_records_the_python_version(mod):
    assert mod.provenance()["python"].count(".") == 2


def test_provenance_survives_a_machine_with_no_git(mod, monkeypatch):
    def explode(*a, **k):
        raise FileNotFoundError("no git here")

    monkeypatch.setattr(mod.subprocess, "run", explode)
    out = mod.provenance()
    assert out["git_commit"] is None
    assert out["git_dirty"] is False


def test_tracking_is_off_when_wandb_has_no_key(mod):
    class NoKey:
        class api:
            api_key = None

    assert mod._can_authenticate(NoKey) is False


def test_tracking_is_on_when_wandb_has_a_key(mod):
    class WithKey:
        class api:
            api_key = "abc123"

    assert mod._can_authenticate(WithKey) is True


def test_an_exploding_wandb_is_treated_as_unconfigured(mod):
    class Broken:
        @property
        def api(self):
            raise RuntimeError("wandb is unwell")

    assert mod._can_authenticate(Broken()) is False


# --------------------------------------------------------------------------
# a whole run
# --------------------------------------------------------------------------

def test_run_reports_the_variant_its_features_and_both_aucs(mod, frame, tmp_path, monkeypatch):
    monkeypatch.setattr(mod, "tracker", lambda *a, **k: None)
    monkeypatch.setattr(mod, "OUTPUT_DIR", tmp_path)
    train, test = frame(n=60), frame(n=20)
    out = mod.run(mod.VARIANTS["baseline"], train, test)
    assert out["variant"] == "baseline"
    assert out["n_features"] > 0
    assert 0.0 <= out["test_auc"] <= 1.0
    assert "precision_at_k" in out


def test_main_writes_metrics_json(mod, frame, tmp_path, monkeypatch):
    monkeypatch.setattr(mod, "tracker", lambda *a, **k: None)
    monkeypatch.setattr(mod, "OUTPUT_DIR", tmp_path)
    monkeypatch.setattr(mod.pd, "read_parquet", lambda path: frame(n=40))
    monkeypatch.setattr(mod.sys, "argv", ["train.py", "--variant", "baseline"])

    mod.main()

    written = json.loads((tmp_path / "metrics.json").read_text())
    assert written["variant"] == "baseline"


def test_running_every_variant_also_writes_the_ablation(mod, frame, tmp_path, monkeypatch):
    monkeypatch.setattr(mod, "tracker", lambda *a, **k: None)
    monkeypatch.setattr(mod, "OUTPUT_DIR", tmp_path)
    monkeypatch.setattr(mod.pd, "read_parquet", lambda path: frame(n=60, form_fields=True))
    monkeypatch.setattr(mod.sys, "argv", ["train.py", "--all"])

    mod.main()

    ablation = json.loads((tmp_path / "ablation.json").read_text())
    assert len(ablation) == len(mod.VARIANTS)


def test_the_default_variant_is_the_baseline(mod, frame, tmp_path, monkeypatch):
    seen = []
    monkeypatch.setattr(mod, "tracker", lambda *a, **k: None)
    monkeypatch.setattr(mod, "OUTPUT_DIR", tmp_path)
    monkeypatch.setattr(mod.pd, "read_parquet", lambda path: frame(n=40))
    monkeypatch.setattr(mod.sys, "argv", ["train.py"])
    monkeypatch.delenv("VARIANT", raising=False)

    real_run = mod.run

    def spy(variant, *a, **k):
        seen.append(variant.name)
        return real_run(variant, *a, **k)

    monkeypatch.setattr(mod, "run", spy)
    mod.main()
    assert seen == ["baseline"]


def test_decay_curve_scores_each_year_after_the_training_window(mod, frame, monkeypatch):
    monkeypatch.setattr(mod, "tracker", lambda *a, **k: None)
    years = (2015, 2016, 2017, 2018, 2019)
    curve = mod.decay_curve(frame(n=600, years=years), frame(n=100, years=years),
                            mod.VARIANTS["baseline"])
    assert [point["year"] for point in curve] == [2016, 2017, 2018, 2019]
    assert all(point["years_after_training"] == point["year"] - 2015 for point in curve)


def test_decay_curve_skips_a_year_with_too_little_data(mod, frame, monkeypatch):
    monkeypatch.setattr(mod, "tracker", lambda *a, **k: None)
    curve = mod.decay_curve(frame(n=60), frame(n=20), mod.VARIANTS["baseline"])
    assert curve == []


def test_a_dataframe_round_trips_through_prepare_and_align(mod, frame):
    train, test = frame(n=60), frame(n=20)
    X_train, _ = mod.prepare(train)
    X_test, _ = mod.prepare(test)
    assert isinstance(mod.align(X_train, X_test), pd.DataFrame)
