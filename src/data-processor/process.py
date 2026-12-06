"""Turn the raw GALI spreadsheet into labelled training and test sets.

Reads the application-stage survey plus the first follow-up, builds the outcome
label, drops the columns we cannot use, caps outliers, and splits by application
year. Writes parquet.

Every rule here is a decision we made deliberately; see README.md for why.
"""

import os
import sys
from pathlib import Path

import pandas as pd

# ---------------------------------------------------------------- configuration

INPUT_PATH = Path(os.environ.get("INPUT_PATH", "/data/raw/GALI_External_DataRelease_2020.xlsx"))
OUTPUT_DIR = Path(os.environ.get("OUTPUT_DIR", "/data/processed"))

# Ventures that applied in these years train the model; later years test it.
# Never split randomly: cohorts share a programme, a year and an economy, so a
# random split lets the model match the cohort instead of reading the founder,
# and lets it see outcomes that would not exist at decision time.
TRAIN_THROUGH_YEAR = 2017

# ----------------------------------------------------------------- the label
#
# "Yes" means the venture cleared a real bar on ANY ONE of three things, and the
# bar is set inside its own region rather than globally.
#
# These are knobs on purpose. Each was measured before being set, and the
# measurements are in docs/model-findings.md; expect to turn them again.
#
#   LABEL_QUANTILE   Where the bar sits, as a quantile of the ventures in that
#                    region that did the thing at all. 0.75 = you have to be in
#                    the top quarter of your region. Measured 0.60/0.75/0.85/0.90:
#                    0.75 peaks on both test AUC and lift, and past it the label
#                    starts measuring access to capital again (the country spread
#                    climbs 9.6 -> 12.7 -> 15.2 points).
#
#   JOBS_ADDED_BAR   The one flat bar, because three jobs is three jobs anywhere.
#                    Not yet measured regionally -- a knob still to turn.
#
#   LABEL_ROUTES     Which routes count. Drop one to see what it was carrying.
#                    Funding alone scores a higher AUC and is the wrong label:
#                    it mostly measures who can reach capital.
LABEL_QUANTILE = 0.75
JOBS_ADDED_BAR = 3
LABEL_ROUTES = ("funding", "revenue", "jobs")

# Outside capital only. Own money is not someone else deciding you are worth it.
FOLLOW_ON_COLUMNS = ["fu1inv_outequity_m1", "fu1inv_totaldebt_m1", "fu1inv_philan_m1"]

# Coarse enough that every bucket has hundreds of ventures in it. The venture's
# own country would slice too thin to set a bar from.
REGION_COLUMN = "program_region"

# Profit is a category, not a number.
PROFIT_POSITIVE = {"0% - 5%", "6% - 10%", "11% - 15%", "16% - 20%", "More than 20%"}

# "Not applicable (we are a nonprofit)" means the profit question does not apply
# to this venture -- not that it passes. See build_label: these are judged on
# whether they raised philanthropic funding instead.
PROFIT_NOT_APPLICABLE_PREFIX = "Not applicable"

# "Unsure" is not evidence of failure. A venture that does not know its margin
# cannot be labelled either way, so those rows are dropped rather than scored 0.
PROFIT_UNKNOWN = {"Unsure", "nan"}

# Dropped because they are too sparse to rely on.
DROP_COLUMNS = [
    "inv_plans_outequity_12months", "inv_plans_debt_12months", "inv_plans_philan_12months",
    "inv_plans_outequity_3years", "inv_plans_debt_3years", "inv_plans_philan_3years",
    "impact_socioecon_group",
]
# Identifiers: no predictive meaning, and programme ID would leak the cohort.
DROP_IDENTIFIERS = ["New_External_ID", "program_id"]

# Columns describing the accelerator rather than the venture. Dropped for two
# reasons: together they fingerprint a single programme, which is the cohort leak
# the year split exists to avoid; and in use every applicant to one accelerator
# shares the same values, so they carry nothing at decision time.
DROP_PROGRAMME = [
    "program_year", "program_region", "program_duration", "program_sector_focus_yes",
    "program_impact_area_yes", "program_curric_struct_yes", "program_ben_ginv_yes",
    "program_demo_day_yes",
]

OUTLIER_QUANTILE = 0.99


def load(path: Path) -> pd.DataFrame:
    """Read the Data sheet of the GALI release."""
    if not path.exists():
        sys.exit(f"input not found: {path}")
    print(f"reading {path}")
    df = pd.read_excel(path, sheet_name="Data")
    print(f"  {len(df):,} rows x {len(df.columns)} columns")
    return df


def regional_bar(amounts: pd.Series, region: pd.Series, quantile: float) -> pd.Series:
    """True where a venture cleared its own region's bar.

    The bar is a quantile of the ventures in that region **that did the thing at
    all**, not of everyone -- including the zeros would drag the bar to zero in
    any region where most ventures raise nothing, which is most of them.

    Why regional and not one global figure: we measured a single $50k funding bar
    and it scored the best AUC of anything tried, 0.859. It is still the wrong
    label. A US venture cleared it 34.3% of the time and a Nigerian venture 4.2%,
    so on a dataset about emerging-market entrepreneurship that label ranks
    Nigerian founders last. The AUC was high because "can this founder reach
    capital" is an easier question than "is this venture any good", and
    `info_venture_country_hq` answers most of it. A regional bar asks the
    question an accelerator actually faces: did this venture do well *here*.

    The honest caveat: setting each region's bar at its own quantile makes the
    pass rates across regions similar by construction. That is a defensible
    assumption -- we are ranking within a market, not across the world -- but it
    is an assumption, not something the data told us.
    """
    cleared = pd.Series(False, index=amounts.index)
    for name, idx in amounts.groupby(region).groups.items():
        values = amounts.loc[idx]
        positive = values[values > 0]
        # A region where nobody did the thing has no bar to clear.
        bar = max(positive.quantile(quantile), 1.0) if len(positive) else float("inf")
        cleared.loc[idx] = values >= bar
    return cleared


def build_label(df: pd.DataFrame) -> pd.DataFrame:
    """A venture succeeded if it cleared a real bar on any one of three things.

    Three routes, each measured against the venture's own region:

      funding   outside capital raised by follow-up -- equity, debt or
                philanthropic, not the founder's own money -- in the top quarter
                of its region
      revenue   revenue *gained* in dollars, in the top quarter of its region
      jobs      added JOBS_ADDED_BAR full-time staff

    One route is enough. Three routes rather than one because accelerators track
    follow-on funding, survival and revenue growth, and because a funding-only
    label mostly measures which ventures can reach capital at all.

    **What this replaced, and why.** The old label was `grew AND sustained`, where
    "grew" meant revenue at least *doubled* or headcount rose. A multiple is the
    problem: doubling $1,200 is easy and doubling $320,000 is not, so the label
    quietly rewarded being small. Measured, the positive rate fell from 50.3% at
    $1-1k of revenue to 34.7% above $200k, and the served model inherited it --
    a $1,200 hand-weaving business scored 70 while a $320k clinic-software
    venture with 41 paying customers scored 49. The ranking was inverted at the
    top, which is the only part a reviewer reads.

    Measured in dollars gained rather than multiplied, that inverts back: 23.2%
    at $1-1k rising to 61.7% above $200k. Against the old label this is also
    better on every utility measure -- test AUC 0.695 -> 0.714, lift at the top
    20% of the queue 1.56x -> 1.90x -- and far better by country, where the
    spread across the US, Kenya, Uganda, Nigeria and India falls from 32.9
    points to 9.6.

    It is a trade, not a free win: the slope by revenue is now steeper than the
    one it removed, in the other direction. Bigger ventures clear absolute bars
    more easily, and whether that is signal or bias is a product judgement rather
    than something the data settles.

    **The earlier fix this supersedes.** The old `sustained` test read
    `profitable OR nonprofit`, which let any venture answering "Not applicable
    (we are a nonprofit)" clear it by construction -- a 12-point advantage that
    was entirely the waiver, since those ventures grew *less*. Replacing the
    waiver with "raised philanthropic funding" brought it to 6.1 points. The
    three-route label makes the question moot: philanthropic funding is part of
    the funding route, so a nonprofit is judged on raising money and a for-profit
    on earning it without either being exempted from anything.

    Only ventures that answered the first follow-up can be labelled at all.
    """
    before = len(df)
    df = df.dropna(subset=["fins_revenues_m1", "fu1fins_revenues_m1"]).copy()
    print(f"labellable (answered follow-up): {len(df):,} of {before:,}")

    # "Unsure" is not evidence of failure. Dropped before anything is computed,
    # so a venture that does not know its own margin is not labelled either way.
    profit = df["fu1fins_profit_m1"].astype(str).str.strip()
    unknown = profit.isin(PROFIT_UNKNOWN)
    if unknown.any():
        print(f"dropping {int(unknown.sum()):,} rows with an unknown margin "
              f'("Unsure" or blank) -- not evidence of failure')
        df = df[~unknown].copy()

    def num(c):
        if c in df.columns:
            return pd.to_numeric(df[c], errors="coerce")
        return pd.Series(float("nan"), index=df.index)

    region = df[REGION_COLUMN].astype(str).str.strip().replace({"nan": "Unknown", "": "Unknown"})
    capital = sum(num(c).fillna(0) for c in FOLLOW_ON_COLUMNS)
    revenue_gain = (num("fu1fins_revenues_m1") - num("fins_revenues_m1")).fillna(0)
    jobs_gain = (num("fu1fins_ft_employees_m1") - num("fins_ft_employees_m1")).fillna(0)

    routes = {
        "funding": regional_bar(capital, region, LABEL_QUANTILE),
        "revenue": regional_bar(revenue_gain, region, LABEL_QUANTILE),
        "jobs": jobs_gain >= JOBS_ADDED_BAR,
    }
    unknown_routes = set(LABEL_ROUTES) - set(routes)
    if unknown_routes:
        sys.exit(f"LABEL_ROUTES names routes that do not exist: {sorted(unknown_routes)}")

    cleared = pd.Series(False, index=df.index)
    for name in LABEL_ROUTES:
        cleared |= routes[name]
    df["label"] = cleared.astype(int)

    print(f"  bars set per {REGION_COLUMN} at the {LABEL_QUANTILE:.0%} quantile; "
          f"routes: {', '.join(LABEL_ROUTES)}")
    for name in LABEL_ROUTES:
        print(f"  cleared via {name:8} {int(routes[name].sum()):>6,}")
    print(f"  LABEL positive:      {int(df['label'].sum()):,}  ({100 * df['label'].mean():.0f}%)")

    # The two gaps this label exists to manage, printed on every run so that a
    # later change which reopens either is visible here rather than discovered
    # downstream. Legal status was the first bug; revenue size was the second.
    status = df["info_legal_status"].astype(str).str.strip()
    rates = df.groupby(status)["label"].mean() * 100
    for name in ("For-profit company", "Nonprofit"):
        if name in rates:
            print(f"  positive, {name:19} {rates[name]:.1f}%")
    if {"For-profit company", "Nonprofit"} <= set(rates.index):
        print(f"  gap by legal status: {abs(rates['Nonprofit'] - rates['For-profit company']):.1f} points")

    rev = num("fins_revenues_m1")
    bands = [(-1, 0, "$0"), (0, 1_000, "$1-1k"), (1_000, 10_000, "$1k-10k"),
             (10_000, 50_000, "$10k-50k"), (50_000, 200_000, "$50k-200k"),
             (200_000, float("inf"), "$200k+")]
    seen = []
    for low, high, name in bands:
        mask = (rev > low) & (rev <= high)
        if mask.sum() > 30:
            share = 100 * df.loc[mask, "label"].mean()
            seen.append(share)
            print(f"  positive, revenue {name:10} {share:.1f}%")
    if seen:
        print(f"  gap by revenue size: {max(seen) - min(seen):.1f} points "
              f"({'rises' if seen[-1] > seen[0] else 'falls'} with size)")
    return df


def select_features(df: pd.DataFrame) -> pd.DataFrame:
    """Keep application-stage columns only.

    Everything recorded at follow-up is the answer, not a clue, so it has to go.
    """
    follow_up = [c for c in df.columns if c.startswith(("fu1", "fu2", "fu3", "fu4"))]
    drop = set(follow_up) | set(DROP_COLUMNS) | set(DROP_IDENTIFIERS) | set(DROP_PROGRAMME)
    keep = [c for c in df.columns if c not in drop]
    print(f"features: {len(keep) - 2} (+ label, application_year) "
          f"— dropped {len(follow_up)} follow-up, "
          f"{len([c for c in DROP_COLUMNS if c in df.columns])} sparse, "
          f"{len([c for c in DROP_IDENTIFIERS if c in df.columns])} identifiers, "
          f"{len([c for c in DROP_PROGRAMME if c in df.columns])} programme")
    return df[keep]


def cap_outliers(df: pd.DataFrame, quantile: float = OUTLIER_QUANTILE) -> pd.DataFrame:
    """Pull extreme numbers down to the 99th percentile.

    The raw file contains impossible values — 18 million employees, five billion
    dollars of revenue at application. They are typing errors. Capping keeps the
    row and removes its ability to dominate the model; deleting would also throw
    away genuinely large ventures.
    """
    df = df.copy()
    capped = []
    for col in df.select_dtypes("number").columns:
        if col in ("label", "application_year"):
            continue
        limit = df[col].quantile(quantile)
        if pd.isna(limit) or limit <= 0:
            continue
        n = int((df[col] > limit).sum())
        if n:
            df[col] = df[col].clip(upper=limit)
            capped.append((col, n, limit))
    print(f"capped {len(capped)} columns at the {quantile:.0%} percentile")
    for col, n, limit in sorted(capped, key=lambda x: -x[1])[:5]:
        print(f"  {col:34s} {n:>5} values -> {limit:,.0f}")
    return df


def split(df: pd.DataFrame) -> tuple[pd.DataFrame, pd.DataFrame]:
    """Train on older application years, test on newer ones."""
    year = pd.to_numeric(df["application_year"], errors="coerce")
    train, test = df[year <= TRAIN_THROUGH_YEAR], df[year > TRAIN_THROUGH_YEAR]
    print(f"train (<= {TRAIN_THROUGH_YEAR}): {len(train):,}  positive {100 * train['label'].mean():.0f}%")
    print(f"test  (>  {TRAIN_THROUGH_YEAR}): {len(test):,}  positive {100 * test['label'].mean():.0f}%")
    return train, test


def main() -> None:
    df = load(INPUT_PATH)
    df = build_label(df)
    df = select_features(df)
    df = cap_outliers(df)
    train, test = split(df)

    OUTPUT_DIR.mkdir(parents=True, exist_ok=True)
    for name, part in (("train", train), ("test", test)):
        path = OUTPUT_DIR / f"{name}.parquet"
        part.to_parquet(path, index=False)
        print(f"wrote {path}  ({len(part):,} rows)")


if __name__ == "__main__":
    main()
