"""Train a ranker on labelled GALI applications.

The job is to order applicants, not to classify them, so the headline number is
AUC: how often the model puts a venture that succeeded above one that did not.
0.50 is a coin flip.

Four variants, run as an ablation. Each one adds a single decision to the one
before it, so the table of results says what each decision cost:

    baseline    everything, as Milestone 2 shipped it
    fair        minus the five features a founder cannot change
    tuned       ... and regularized harder, to close the train/test gap
    noprofit    ... and without fins_profit_m1, which is partly circular

Run one with `--variant fair`, or all four with `--all`.

Also reports which features carry the ranking -- that list is what the real
application form asks for, see docs/application-schema.md -- and how fast the
model goes stale.
"""

import argparse
import json
import os
import platform
import subprocess
import sys
from dataclasses import dataclass, field
from pathlib import Path

import joblib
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

# Features the application form does not ask for, and the model is therefore not
# trained on (docs/application-schema.md, part 3).
#
# Two kinds, and the distinction matters:
#
#   PROTECTED -- gender, age, country of birth, country of residence. A founder
#   cannot change any of these, and "you ranked 400th partly because of where you
#   were born" is not a sentence we are willing to defend.
#
#   NOT the venture's own country. info_venture_country and info_venture_country_hq
#   stay in: where a venture operates is a business fact the founders chose, and
#   accelerators legitimately run regional programmes.
#
# This list is built by rule, not by hand, because the first attempt dropped only
# the five that happened to appear in the top-25 importances and left
# found_name1_age and found_name1_job1_country behind -- which then came straight
# back as the 2nd and 9th most important features. Gender was missed entirely.
FOUNDERS = ("found_name1", "found_name2", "found_name3")
PROTECTED = (
    [f"{f}_gender" for f in FOUNDERS]          # sex
    + [f"{f}_age" for f in FOUNDERS]           # age
    + [f"{f}_born" for f in FOUNDERS]          # country of birth
    + [f"{f}_resides" for f in FOUNDERS]       # country of residence
    + [f"{f}_job1_country" for f in FOUNDERS]  # where previous jobs were, which is
    + [f"{f}_job2_country" for f in FOUNDERS]  # a proxy for the two above
    + ["impact_demog_group"]                   # demographic group impacted
)

CIRCULAR = ["fins_profit_m1"]

# Exactly the fields the application form collects (docs/application-schema.md,
# part 2). The other variants train on all 174-180 surviving GALI columns, but the
# form only ever asks 20 of them -- so serving one of those models means scoring a
# row with 150+ values missing, which is training-serving skew built in by design.
# The model we actually serve has to be trained on what the form actually asks.
FORM_FIELDS = [
    # venture
    "info_legal_status", "info_venture_country_hq", "info_sector", "info_has_website",
    # money
    "fins_revenues_m1", "fins_revenues_sincefound", "inv_outequity_sincefound",
    "inv_ownmoney_sincefound", "inv_totaldebt_m1", "info_financial_goals",
    "info_target_margin",
    # size
    "fins_ft_employees_m1", "fins_pt_employees_m1",
    # team
    "found_additional_cnt", "found_name2_education", "found_name3_education",
    "found_name2_prior_np",
    # all seven accelerator-benefit rankings, because a ranking with items missing
    # is not a ranking
    "accel_ben_rank_network", "accel_ben_rank_business_skills",
    "accel_ben_rank_mentorship", "accel_ben_rank_access_investors",
    "accel_ben_rank_direct_funding", "accel_ben_rank_access_entreprene",
    "accel_ben_rank_aware_cred",
    # undecided: included here, and the `form_noprofit` variant drops it
    "fins_profit_m1",
]



@dataclass
class Variant:
    """One training run: which features to drop, and how hard to regularize."""

    name: str
    why: str
    drop: list[str] = field(default_factory=list)
    keep: list[str] | None = None   # if set, train on only these columns
    params: dict = field(default_factory=dict)

    def hyperparameters(self) -> dict:
        base = dict(
            max_iter=300,
            learning_rate=0.06,
            max_leaf_nodes=31,
            l2_regularization=1.0,
            min_samples_leaf=20,
            max_features=1.0,
            categorical_features="from_dtype",
            early_stopping=True,
            validation_fraction=0.15,
            random_state=SEED,
        )
        base.update(self.params)
        return base


# Tuned harder than the baseline: shallower trees, more samples per leaf, a
# stronger L2 penalty, and only a subset of features considered per split. Each
# of those makes it harder for the model to memorise a training row.
TUNING = dict(
    learning_rate=0.04,
    max_leaf_nodes=15,
    min_samples_leaf=60,
    l2_regularization=10.0,
    max_features=0.7,
)

VARIANTS = {
    "baseline": Variant(
        name="baseline",
        why="everything, as Milestone 2 shipped it. The reference the others are measured against.",
    ),
    "fair": Variant(
        name="fair",
        why="minus the 19 protected founder characteristics. Measures what fairness costs.",
        drop=PROTECTED,
    ),
    "tuned": Variant(
        name="tuned",
        why="fair, and regularized harder. Measures how much of the 0.880/0.679 gap closes.",
        drop=PROTECTED,
        params=TUNING,
    ),
    "noprofit": Variant(
        name="noprofit",
        why="fair and tuned, and without fins_profit_m1. Decides whether that field stays on the form.",
        drop=PROTECTED + CIRCULAR,
        params=TUNING,
    ),
    "form": Variant(
        name="form",
        why="only the 25 fields the application form collects. This is the one the API serves.",
        keep=FORM_FIELDS,
        params=TUNING,
    ),
    "form_noprofit": Variant(
        name="form_noprofit",
        why="the form fields without fins_profit_m1. Decides whether that question stays.",
        keep=FORM_FIELDS,
        drop=CIRCULAR,
        params=TUNING,
    ),
}


def prepare(df: pd.DataFrame, drop: list[str] | None = None,
            keep: list[str] | None = None) -> tuple[pd.DataFrame, pd.Series]:
    """Split off the label and make text columns categorical.

    HistGradientBoosting handles categories natively, so no one-hot explosion.
    """
    drop = drop or []
    y = df[LABEL]
    if keep is not None:
        missing = [c for c in keep if c not in df.columns]
        if missing:
            raise KeyError(f"form fields not in the data: {missing}")
        X = df[[c for c in keep if c not in drop]].copy()
    else:
        gone = [LABEL, YEAR] + [c for c in LEAKAGE + drop if c in df.columns]
        X = df.drop(columns=gone)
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


def fit(X: pd.DataFrame, y: pd.Series, params: dict) -> HistGradientBoostingClassifier:
    model = HistGradientBoostingClassifier(**params)
    model.fit(X, y)
    return model


def auc(model, X: pd.DataFrame, y: pd.Series) -> float:
    return roc_auc_score(y, model.predict_proba(X)[:, 1])


def precision_at_k(model, X: pd.DataFrame, y: pd.Series,
                   fractions=(0.05, 0.10, 0.20, 0.30)) -> dict:
    """How good is the top of the queue -- which is the only part anyone reads.

    AUC answers "pick one good venture and one bad one at random; how often does
    the model rank the good one higher?" Nobody uses the tool that way. A reviewer
    reads from the top until their interview slots run out and never sees the rest,
    so the measure that matches the product is: of the top k, how many were good?

    Reported against the base rate, because precision alone is not interpretable.
    If 33% of applicants are good, then 33% precision is what guessing gets you;
    the number worth quoting is the lift over that.

    k is a fraction rather than a count so it is comparable across cohort sizes.
    """
    scores = model.predict_proba(X)[:, 1]
    truth = y.to_numpy()
    base = float(truth.mean())
    # Descending by score. argsort is ascending, so negate.
    order = (-scores).argsort(kind="stable")

    out = {"base_rate": round(base, 4), "k": {}}
    for f in fractions:
        n = max(1, int(round(len(truth) * f)))
        hits = int(truth[order[:n]].sum())
        precision = hits / n
        out["k"][f"top_{int(f * 100)}pct"] = {
            "n": n,
            "hits": hits,
            "precision": round(precision, 4),
            # How many more good ventures than reading in arbitrary order.
            "lift": round(precision / base, 3) if base else None,
        }
    return out


def decay_curve(train: pd.DataFrame, test: pd.DataFrame, variant: Variant) -> list[dict]:
    """How fast does the model go stale?

    Our held-out test measures a gap of about a year. In use the gap is closer to
    seven -- GALI ends in 2019 and the tool runs in 2026. So train on the earliest
    years only, then score each later year separately and look at the slope.
    """
    everything = pd.concat([train, test], ignore_index=True)
    year = pd.to_numeric(everything[YEAR], errors="coerce")

    early = everything[year <= 2015]
    X_early, y_early = prepare(early, variant.drop, variant.keep)
    model = fit(X_early, y_early, variant.hyperparameters())

    rows = []
    for target in range(2016, 2020):
        part = everything[year == target]
        if len(part) < 100:
            continue
        X, y = prepare(part, variant.drop, variant.keep)
        rows.append({
            "year": target,
            "years_after_training": target - 2015,
            "n": len(part),
            "auc": round(auc(model, align(X_early, X), y), 3),
        })
    return rows


def provenance() -> dict:
    """What produced this model, so a score can be traced back to a commit.

    A reviewer who asks "why did this venture rank 12th?" needs an answer that
    starts with which model answered, and this is where that starts.
    """
    def git(*args: str) -> str | None:
        try:
            out = subprocess.run(["git", *args], capture_output=True, text=True, timeout=5)
            return out.stdout.strip() or None
        except Exception:
            return None

    return {
        "git_commit": git("rev-parse", "HEAD"),
        "git_branch": git("rev-parse", "--abbrev-ref", "HEAD"),
        "git_dirty": bool(git("status", "--porcelain")),
        "python": platform.python_version(),
    }


def _can_authenticate(wandb) -> bool:
    """True if wandb has a usable key, from anywhere it looks for one.

    Deliberately asks the library instead of inspecting the environment:
    WANDB_API_KEY, `wandb login`'s stored credentials and netrc all count, and
    only wandb knows how it resolves them.
    """
    try:
        return bool(wandb.api.api_key)
    except Exception:
        return False


def tracker(variant: Variant, params: dict, n_train: int, n_test: int, n_features: int):
    """Open a Weights & Biases run, or return None if tracking is not configured.

    Training must not depend on the tracker being available -- the pipeline in
    step 9 and the Vertex job in step 8 both have to work whether or not a key
    is set. One run is open at a time: logging follows whichever run is open and
    never replays earlier events into a run opened later.
    """
    try:
        import wandb
    except ImportError:
        print("  (wandb not installed -- tracking skipped, training continues)")
        return None

    # Ask wandb whether it can authenticate, rather than reading WANDB_API_KEY
    # ourselves. This used to check only the environment variable, which meant
    # a machine logged in with `wandb login` -- which sets no variable -- was
    # told tracking was not configured and trained without logging anything.
    #
    # That is not a hypothetical. Every model-form artifact in the store is
    # from 9 November and tops out at test AUC 0.6952, while the model actually
    # shipped scores 0.7138: the build_label fix was trained on a logged-in
    # laptop with no WANDB_API_KEY set, so the best model the project has was
    # never recorded. One printed line of "tracking skipped" is easy to miss.
    if os.environ.get("WANDB_MODE") != "offline" and not _can_authenticate(wandb):
        print("  (no W&B credentials -- tracking skipped, training continues)")
        print("  (set WANDB_API_KEY or run `wandb login` if this model should be recorded)")
        return None

    return wandb.init(
        project=os.environ.get("WANDB_PROJECT", "accelerate-the-accelerators"),
        name=variant.name,
        job_type="train",
        config={
            "variant": variant.name,
            "why": variant.why,
            "dropped_features": variant.drop,
            "leakage_removed": LEAKAGE,
            "n_train": n_train,
            "n_test": n_test,
            "n_features": n_features,
            "seed": SEED,
            **{k: v for k, v in params.items() if k != "categorical_features"},
            **provenance(),
        },
    )


def run(variant: Variant, train: pd.DataFrame, test: pd.DataFrame) -> dict:
    print(f"\n{'=' * 72}\n{variant.name}  --  {variant.why}\n{'=' * 72}")

    X_train, y_train = prepare(train, variant.drop, variant.keep)
    X_test, y_test = prepare(test, variant.drop, variant.keep)
    X_test = align(X_train, X_test)
    params = variant.hyperparameters()

    print(f"train {len(train):,} rows   test {len(test):,} rows   "
          f"{X_train.shape[1]} features"
          + (f"   (dropped {len(variant.drop)})" if variant.drop else ""))

    wb = tracker(variant, params, len(train), len(test), int(X_train.shape[1]))

    model = fit(X_train, y_train, params)
    train_auc, test_auc = auc(model, X_train, y_train), auc(model, X_test, y_test)
    gap = train_auc - test_auc
    print(f"\nAUC  train {train_auc:.3f}   test {test_auc:.3f}   gap {gap:+.3f}   (0.50 = coin flip)")

    # The measure that matches how a reviewer uses this: they read the top of the
    # queue and stop. See precision_at_k.
    pak = precision_at_k(model, X_test, y_test)
    print(f"\ntop of the queue (test set, base rate {pak['base_rate']:.1%})")
    for label, row in pak["k"].items():
        print(f"  {label:11s} n={row['n']:>5,}  {row['hits']:>4,} good  "
              f"precision {row['precision']:.1%}  lift {row['lift']:.2f}x")

    # What is actually carrying the ranking. This list is what the real
    # application form asks founders for.
    imp = permutation_importance(model, X_test, y_test, n_repeats=5,
                                 random_state=SEED, scoring="roc_auc")
    ranked = (pd.Series(imp.importances_mean, index=X_test.columns)
              .sort_values(ascending=False))
    print("\ntop 15 features")
    for name, score in ranked.head(15).items():
        print(f"  {name:38s} {score:+.4f}")

    print("\nhow fast it goes stale (trained on 2013-2015 only)")
    curve = decay_curve(train, test, variant)
    for row in curve:
        print(f"  {row['year']}  +{row['years_after_training']}y  n={row['n']:>5,}  AUC {row['auc']:.3f}")

    metrics = {
        "variant": variant.name,
        "why": variant.why,
        "train_auc": round(train_auc, 4),
        "test_auc": round(test_auc, 4),
        "gap": round(gap, 4),
        "precision_at_k": pak,
        "n_train": len(train),
        "n_test": len(test),
        "n_features": int(X_train.shape[1]),
        "dropped_features": variant.drop,
        "hyperparameters": {k: v for k, v in params.items() if k != "categorical_features"},
        "top_features": {k: round(float(v), 5) for k, v in ranked.head(25).items()},
        "decay_curve": curve,
        "provenance": provenance(),
    }

    # The model itself, and enough beside it that the API can serve a score and
    # say which model produced it. Step 10 reads feature_order to build the
    # single-row frame it scores.
    out = OUTPUT_DIR / variant.name
    out.mkdir(parents=True, exist_ok=True)
    joblib.dump(
        {
            "model": model,
            "feature_order": list(X_train.columns),
            "categories": {
                col: list(X_train[col].cat.categories)
                for col in X_train.select_dtypes("category").columns
            },
            "variant": variant.name,
        },
        out / "model.joblib",
    )
    (out / "metrics.json").write_text(json.dumps(metrics, indent=2))
    print(f"\nwrote {out / 'model.joblib'} and {out / 'metrics.json'}")

    if wb is not None:
        import wandb
        wb.summary.update({
            "train_auc": train_auc,
            "test_auc": test_auc,
            "gap": gap,
            "n_features": int(X_train.shape[1]),
            # The product-facing numbers, so the W&B comparison table can be sorted
            # by what a reviewer would actually feel.
            "base_rate": pak["base_rate"],
            "precision_at_20pct": pak["k"]["top_20pct"]["precision"],
            "lift_at_20pct": pak["k"]["top_20pct"]["lift"],
        })
        # log -> curves, summary -> the comparison table
        for row in curve:
            wandb.log({"decay/auc": row["auc"], "decay/years_after_training":
                       row["years_after_training"], "decay/year": row["year"]})
        wandb.log({"top_features": wandb.Table(
            columns=["feature", "importance"],
            data=[[k, float(v)] for k, v in ranked.head(25).items()],
        )})
        art = wandb.Artifact(f"model-{variant.name}", type="model", metadata=metrics)
        art.add_file(str(out / "model.joblib"))
        art.add_file(str(out / "metrics.json"))
        wb.log_artifact(art)
        wb.finish()   # close this run before the next one opens

    return metrics


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--variant", choices=list(VARIANTS), default=os.environ.get("VARIANT"))
    ap.add_argument("--all", action="store_true", help="run every variant, in order")
    args = ap.parse_args()

    train = pd.read_parquet(DATA_DIR / "train.parquet")
    test = pd.read_parquet(DATA_DIR / "test.parquet")

    if args.all:
        chosen = list(VARIANTS.values())
    elif args.variant:
        chosen = [VARIANTS[args.variant]]
    else:
        chosen = [VARIANTS["baseline"]]

    results = [run(v, train, test) for v in chosen]

    if len(results) > 1:
        print(f"\n{'=' * 72}\nwhat each decision cost\n{'=' * 72}")
        print(f"{'variant':12s} {'features':>9s} {'train':>7s} {'test':>7s} {'gap':>7s} "
              f"{'p@20%':>7s} {'lift':>6s}")
        for m in results:
            p20 = m["precision_at_k"]["k"]["top_20pct"]
            print(f"{m['variant']:12s} {m['n_features']:>9d} "
                  f"{m['train_auc']:>7.3f} {m['test_auc']:>7.3f} {m['gap']:>7.3f} "
                  f"{p20['precision']:>7.1%} {p20['lift']:>5.2f}x")
        OUTPUT_DIR.mkdir(parents=True, exist_ok=True)
        (OUTPUT_DIR / "ablation.json").write_text(json.dumps(results, indent=2))
        print(f"\nwrote {OUTPUT_DIR / 'ablation.json'}")

    # Keep the old location working: whichever variant ran last writes here too,
    # so docs/evidence and anything reading data/models/metrics.json still work.
    OUTPUT_DIR.mkdir(parents=True, exist_ok=True)
    (OUTPUT_DIR / "metrics.json").write_text(json.dumps(results[-1], indent=2))


if __name__ == "__main__":
    sys.exit(main())
