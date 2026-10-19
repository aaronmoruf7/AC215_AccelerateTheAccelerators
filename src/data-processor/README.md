# data-processor

Turns the raw GALI spreadsheet into labelled training and test sets.

```bash
docker build -t data-processor .
docker run --rm -v "$PWD/../../data":/data data-processor
# -> /data/processed/train.parquet, /data/processed/test.parquet
```

Reads `INPUT_PATH` (default `/data/raw/GALI_External_DataRelease_2020.xlsx`) and writes to
`OUTPUT_DIR` (default `/data/processed`).

## What it produces

| | rows | positive |
|---|---|---|
| train, applied 2013–2017 | 6,410 | 43% |
| test, applied 2018–2019 | 3,157 | 47% |

191 feature columns, plus `label` and `application_year`.

## The decisions, and why

### Only 9,567 of 23,364 ventures can be labelled

A venture is only labellable if it answered the **first follow-up survey**, a year after applying.
13,797 never did.

⚠️ **This biases the data and we should say so.** Ventures that fail are less likely to answer a
survey, so the ones we learn from are disproportionately survivors who stayed in touch.

### The label: grew, and not losing money

```
grew        revenue OR full-time headcount higher one year later
and         profit margin positive, OR a nonprofit where profit does not apply
```

- grew: **6,645**
- grew and profitable: **3,827**
- grew, nonprofit: **439**
- **label positive: 4,266 (45%)**

**Why not growth alone.** 2,060 ventures grew while still losing money. Growth by itself would score
those as wins.

**Why nonprofits count.** Profit is recorded as "Not applicable" for them, so strictly they can never
be profitable. A quarter of this dataset is nonprofit or cover-costs-only — excluding them would
teach the model that impact ventures are failures.

**Profit is a category, not a number.** A pull-down: `Negative ROI`, `0% - 5%`, `6% - 10%`,
`11% - 15%`, `16% - 20%`, `More than 20%`, `Unsure`, `Not applicable (we are a nonprofit)`.

### Features: application-stage only

Dropped:

- **404 follow-up columns** (`fu1`–`fu4`). These are the answer, not a clue.
- **7 sparse columns.** `inv_plans_*` is 20–50% populated; `impact_socioecon_group` is 9%.
- **2 identifiers.** `New_External_ID` has no meaning, and `program_id` would let the model match the
  cohort instead of reading the founder.

191 remain. We feed all of them and let the model show which matter — that shortlist is also what the
real application form should ask for.

### Outliers are capped, not deleted

The raw file contains impossible values: **18,000,000 employees**, **$5,002,502,344 of revenue** at
application. Typing errors — someone put revenue in the headcount box, or added zeros.

35 numeric columns are clipped at their 99th percentile. Capping keeps the row and removes its
ability to dominate; deleting would also throw away genuinely large ventures.

### Split by year, never randomly

Train on ventures that **applied through 2017**, test on **2018–2019**.

**Why not random.** Two reasons:

1. **Cohorts.** Fifty ventures applied to the same programme, the same year, the same country, in the
   same economy. Split randomly and the model can learn "this cohort did well" and score the held-out
   members correctly without understanding founders at all. The score looks good; the model fails on a
   new accelerator.
2. **It would see the future.** Train on some 2019 ventures and the model knows 2019 outcomes. In real
   use you score applications the day they arrive, when no outcome from that year exists yet.

**And it doubles as the drift test.** If a model trained through 2017 still ranks 2018–2019 well, the
patterns travel. If it collapses, we have measured the staleness instead of guessing at it — worth
reporting either way, because sector patterns from 2013–2019 are certainly out of date.
