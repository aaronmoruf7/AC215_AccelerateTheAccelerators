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

# Revenue has to at least double. A smaller threshold makes almost no difference
# (any-increase is 35% positive, doubling is 26%) because early-stage growth is
# lumpy — ventures go from nothing to something, not from 100 to 103.
REVENUE_MULTIPLE = 2.0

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


def build_label(df: pd.DataFrame) -> pd.DataFrame:
    """A venture succeeded if it grew AND its financial model worked.

    Grew        revenue at least doubled, OR full-time headcount increased
    Sustained   a for-profit earned a positive margin;
                a venture for which profit "is not applicable" raised
                philanthropic funding

    The second test is the part worth explaining, because it used to be unfair.

    It read `profitable OR nonprofit`: a for-profit had to clear two bars, and a
    venture answering "Not applicable (we are a nonprofit)" cleared the second one
    by construction -- the question it would have failed was not asked of it. The
    consequence was not subtle. Nonprofits came out 50.5% positive against 38.5%
    for for-profits, a 12-point gap, while their *growth* rates were 59.8% and
    64.5%. Nonprofits grew slightly less and scored considerably better. The whole
    gap was the waiver, so the model learned to prefer a legal status.

    The fix is to ask every venture the same question -- did your financial model
    work? -- in the currency that model actually runs on. A for-profit answers it
    by earning money. A nonprofit answers it by raising money, which is what
    `fu1inv_philan_m1` records, and it is populated for every venture that chose
    the "not applicable" answer. That brings the gap to 6.1 points, and 280 of
    those 725 ventures raised nothing and now fail a test they used to skip.

    What is left is a finding rather than an artifact: nonprofits that secure
    funding do tend to grow. We are no longer manufacturing that result.

    Note this keys on the venture's own follow-up answer, not on
    `info_legal_status`. The answer is the venture saying which test applies to
    it, which is the thing we need to know; 116 ventures registered as for-profit
    chose it, and legal status can change between application and follow-up.

    Only ventures that answered the first follow-up can be labelled at all.
    """
    before = len(df)
    df = df.dropna(subset=["fins_revenues_m1", "fu1fins_revenues_m1"]).copy()
    print(f"labellable (answered follow-up): {len(df):,} of {before:,}")

    profit = df["fu1fins_profit_m1"].astype(str).str.strip()

    # Drop the rows we cannot judge before computing anything else.
    unknown = profit.isin(PROFIT_UNKNOWN)
    if unknown.any():
        print(f"dropping {int(unknown.sum()):,} rows with an unknown margin "
              f'("Unsure" or blank) -- not evidence of failure')
        df = df[~unknown].copy()
        profit = profit[~unknown]

    num = lambda c: pd.to_numeric(df[c], errors="coerce")
    rev_before, rev_after = num("fins_revenues_m1"), num("fu1fins_revenues_m1")
    # Starting from zero, any revenue at all counts: the multiple is undefined.
    doubled = (
        ((rev_before == 0) & (rev_after > 0))
        | ((rev_before > 0) & (rev_after >= rev_before * REVENUE_MULTIPLE))
    )
    hired = num("fu1fins_ft_employees_m1") > num("fins_ft_employees_m1")
    grew = doubled | hired

    profitable = profit.isin(PROFIT_POSITIVE)
    not_applicable = profit.str.startswith(PROFIT_NOT_APPLICABLE_PREFIX)
    raised = num("fu1inv_philan_m1").fillna(0) > 0
    sustained = profitable | (not_applicable & raised)

    df["label"] = (grew & sustained).astype(int)

    print(f"  revenue doubled:     {int(doubled.sum()):,}")
    print(f"  headcount grew:      {int(hired.sum()):,}")
    print(f"  either (grew):       {int(grew.sum()):,}")
    print(f"  earned a profit:     {int(profitable.sum()):,}")
    print(f"  profit n/a, raised:  {int((not_applicable & raised).sum()):,} "
          f"of {int(not_applicable.sum()):,}")
    print(f"  LABEL positive:      {int(df['label'].sum()):,}  ({100 * df['label'].mean():.0f}%)")

    # Print the gap the label change exists to close, so a later change that
    # reopens it is visible in the processing output rather than discovered later.
    status = df["info_legal_status"].astype(str).str.strip()
    rates = df.groupby(status)["label"].mean() * 100
    for name in ("For-profit company", "Nonprofit"):
        if name in rates:
            print(f"  positive, {name:19} {rates[name]:.1f}%")
    if {"For-profit company", "Nonprofit"} <= set(rates.index):
        print(f"  gap: {abs(rates['Nonprofit'] - rates['For-profit company']):.1f} points")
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
