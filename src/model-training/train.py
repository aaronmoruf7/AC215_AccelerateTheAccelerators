"""Train a ranker on labelled GALI applications.

The job is to order applicants, not to classify them, so the headline number is
AUC: how often the model puts a venture that succeeded above one that did not.
0.50 is a coin flip.

Also reports which features carry the ranking — that list is what the real
application form should ask for — and how fast the model goes stale.
"""

import json
import os
from pathlib import Path

import pandas as pd
from sklearn.ensemble import HistGradientBoostingClassifier
from sklearn.inspection import permutation_importance
from sklearn.metrics import roc_auc_score

DATA_DIR = Path(os.environ.get("DATA_DIR", "/data/processed"))
OUTPUT_DIR = Path(os.environ.get("OUTPUT_DIR", "/data/models"))

LABEL = "label"
YEAR = "application_year"
SEED = 215

# Recorded at or after the accelerator's own decision, so they cannot be inputs
# to a model that replaces that decision:
#   accepted_initial / accepted_final  what the accelerator chose
#   participated                       whether the venture finished the programme
# accepted_* are also empty for every pre-2016 venture, which breaks binning.
LEAKAGE = ["participated", "accepted_initial", "accepted_final"]


def prepare(df: pd.DataFrame) -> tuple[pd.DataFrame, pd.Series]:
    """Split off the label and make text columns categorical.

    HistGradientBoosting handles categories natively, so no one-hot explosion.
    """
    y = df[LABEL]
    X = df.drop(columns=[LABEL, YEAR] + [c for c in LEAKAGE if c in df.columns])
    for col in X.select_dtypes("object").columns:
        X[col] = X[col].astype("category")
    return X, y


def align(train_X: pd.DataFrame, other_X: pd.DataFrame) -> pd.DataFrame:
    """Give the test set the same categories as training.

    A category seen only at test time has no learned effect, so it maps to
    missing rather than silently shifting the encoding.
    """
    other_X = other_X.copy()
    for col in train_X.select_dtypes("category").columns:
        other_X[col] = pd.Categorical(other_X[col], categories=train_X[col].cat.categories)
    return other_X[train_X.columns]


def fit(X: pd.DataFrame, y: pd.Series) -> HistGradientBoostingClassifier:
    model = HistGradientBoostingClassifier(
        max_iter=300,
        learning_rate=0.06,
        max_leaf_nodes=31,
        l2_regularization=1.0,
        categorical_features="from_dtype",
        early_stopping=True,
        validation_fraction=0.15,
        random_state=SEED,
    )
    model.fit(X, y)
    return model


def auc(model, X: pd.DataFrame, y: pd.Series) -> float:
    return roc_auc_score(y, model.predict_proba(X)[:, 1])


def decay_curve(train: pd.DataFrame, test: pd.DataFrame) -> list[dict]:
    """How fast does the model go stale?

    Our held-out test measures a gap of about a year. In use the gap is closer to
    seven — GALI ends in 2019 and the tool runs in 2026. So train on the earliest
    years only, then score each later year separately and look at the slope.
    """
    everything = pd.concat([train, test], ignore_index=True)
    year = pd.to_numeric(everything[YEAR], errors="coerce")

    early = everything[year <= 2015]
    X_early, y_early = prepare(early)
    model = fit(X_early, y_early)

    rows = []
    for target in range(2016, 2020):
        part = everything[year == target]
        if len(part) < 100:
            continue
        X, y = prepare(part)
        rows.append({
            "year": target,
            "years_after_training": target - 2015,
            "n": len(part),
            "auc": round(auc(model, align(X_early, X), y), 3),
        })
    return rows


def main() -> None:
    train = pd.read_parquet(DATA_DIR / "train.parquet")
    test = pd.read_parquet(DATA_DIR / "test.parquet")
    print(f"train {len(train):,} rows   test {len(test):,} rows   {train.shape[1] - 2} features")

    X_train, y_train = prepare(train)
    X_test, y_test = prepare(test)
    X_test = align(X_train, X_test)

    model = fit(X_train, y_train)

    train_auc, test_auc = auc(model, X_train, y_train), auc(model, X_test, y_test)
    print(f"\nAUC  train {train_auc:.3f}   test {test_auc:.3f}   (0.50 = coin flip)")

    # What is actually carrying the ranking. This list is what the real
    # application form should ask founders for.
    imp = permutation_importance(model, X_test, y_test, n_repeats=5,
                                 random_state=SEED, scoring="roc_auc")
    ranked = (pd.Series(imp.importances_mean, index=X_test.columns)
              .sort_values(ascending=False))
    print("\ntop 15 features")
    for name, score in ranked.head(15).items():
        print(f"  {name:38s} {score:+.4f}")

    print("\nhow fast it goes stale (trained on 2013-2015 only)")
    curve = decay_curve(train, test)
    for row in curve:
        print(f"  {row['year']}  +{row['years_after_training']}y  n={row['n']:>5,}  AUC {row['auc']:.3f}")

    OUTPUT_DIR.mkdir(parents=True, exist_ok=True)
    (OUTPUT_DIR / "metrics.json").write_text(json.dumps({
        "train_auc": round(train_auc, 4),
        "test_auc": round(test_auc, 4),
        "n_train": len(train),
        "n_test": len(test),
        "n_features": int(X_train.shape[1]),
        "top_features": {k: round(float(v), 5) for k, v in ranked.head(25).items()},
        "decay_curve": curve,
    }, indent=2))
    print(f"\nwrote {OUTPUT_DIR / 'metrics.json'}")


if __name__ == "__main__":
    main()
