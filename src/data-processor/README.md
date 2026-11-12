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
| train, applied 2013–2017 | 6,019 | 32% |
| test, applied 2018–2019 | 2,982 | 34% |

183 feature columns, plus `label` and `application_year`.

## The decisions, and why

### Only 9,001 of 23,364 ventures end up usable

A venture is only labellable if it answered the **first follow-up survey**, a year after applying.
13,797 never did.

⚠️ **This biases the data and we should say so.** Ventures that fail are less likely to answer a
survey, so the ones we learn from are disproportionately survivors who stayed in touch.

### The label: cleared a real bar, on any one of three things

```
funding   outside capital raised by follow-up -- equity, debt or philanthropic,
          never the founder's own money -- in the TOP QUARTER of its region
revenue   revenue GAINED IN DOLLARS, in the top quarter of its region
jobs      added 3 or more full-time staff
```

**One route is enough.** 2,945 of 9,001 ventures are positive (33%) — 1,026 via funding, 1,129 via
revenue, 1,870 via jobs, with overlap.

The bars, taken from `program_region` at the 75th percentile of the ventures there that did the
thing at all:

| region | funding bar | revenue-gain bar | share passing |
|---|---|---|---|
| Sub-Saharan Africa | **$23,736** | $30,000 | 41.0% |
| South Asia | $80,000 | $65,460 | 38.6% |
| Latin America & Caribbean | $90,000 | $66,435 | 30.6% |
| North America | **$200,000** | $74,500 | 30.3% |
| Other | $80,000 | $66,750 | 32.9% |

A Nairobi venture needs to raise $24k and a US venture $200k. Eight times the bar, because that is
what the top quarter of each market actually did.

`LABEL_QUANTILE`, `JOBS_ADDED_BAR` and `LABEL_ROUTES` are named constants at the top of
`process.py`. Turn them; drop a route to see what it was carrying.

### Why it is built this way

**Why dollars gained and not a multiple.** This is the bug the whole label was rebuilt to fix. The
previous rule required revenue to at least *double*, and doubling $1,200 is easy while doubling
$320,000 is not — so the label quietly rewarded being small. Measured, the positive rate ran 50.3%
at $1–1k of revenue down to 34.7% above $200k, and the served model inherited it exactly: a $1,200
hand-weaving business scored **70** while a $320k clinic-software venture with 41 paying customers
scored **49**. The ranking was inverted at the top, which is the only part of a queue anyone reads.
Measured in dollars gained, that runs the right way: 23.2% at $1–1k rising to 61.7% above $200k.

⚠️ **It is a trade, not a free win.** The slope did not flatten, it reversed and steepened — a
38.6-point spread favouring large ventures where there was a 15.7-point spread favouring small ones.
Bigger ventures clear absolute bars more easily. Whether that is signal or bias is a product
judgement; what can be said is that the direction is now the one a reviewer would expect, and the
old direction was an artifact of dividing.

**Why three routes and not just funding.** Accelerators track follow-on funding, survival and
revenue growth, so all three belong. But the operative reason is that a funding-only label mostly
measures **which ventures can reach capital at all**, which is a fact about a market rather than
about a venture. Measured at the same regional quantile, funding-only scores a *better* test AUC
(0.833, against 0.714) and a 3.13× lift — and it is the wrong label for exactly that reason.

**Why regional bars and not one global figure.** A single global $50k funding bar was measured. It
scored the best AUC of anything tried, 0.859, and is unusable: a US venture cleared it 35.2% of the
time and a Nigerian venture 4.4%. On a dataset about emerging-market entrepreneurship that label
ranks Nigerian founders last. The AUC was high because "can this founder reach capital" is an easier
question than "is this venture any good".

⚠️ **The regional quantile flattens geography partly by construction.** Setting each region's bar at
its own 75th percentile makes the pass rates similar by arithmetic. That is a defensible assumption
— we rank within a market, not across the world — but it is an assumption, and some of the
improvement in the country spread (32.9 points down to 9.6) is the method rather than a finding.

**Why the 75th percentile.** Measured at four levels. q60 gives a 41.1% positive rate, AUC 0.707,
1.71× lift; **q75 gives 32.7%, 0.714, 1.90×**; q85 gives 27.6%, 0.701, 1.89×; q90 gives 25.4%,
0.695, 1.87×. q75 is the peak on both AUC and lift, and past it the country spread climbs back
(9.6 → 12.7 → 15.2) because a stricter bar selects harder for access to capital.

**Why jobs counts at all.** It lets through ventures that hired before they monetised. Without it, a
venture that went from two people to eight on grant funding is a failure. Note this is the one flat
bar — three jobs is three jobs anywhere — while the other two are regional. Not yet measured
regionally.

**Why "Unsure" rows are dropped, not scored zero.** 566 ventures answered `Unsure` on margin, and
the original code labelled all 566 failures — **298 of them despite having grown**. Not knowing your
margin is not evidence of failure, so those rows leave the dataset rather than get guessed at. That
is the difference between the 9,567 that answered the follow-up and the 9,001 that are usable.

### What this replaced, and why the nonprofit question went away

The label used to read `grew AND (profitable OR nonprofit)`. Counting "Not applicable (we are a
nonprofit)" as *passing* the profitability test gave those ventures a free pass: a for-profit had to
grow **and** earn, a nonprofit only had to grow. Measured, that was worth **12 points** — nonprofits
50.5% positive against for-profits' 38.5%, while *growing less* (59.8% against 64.5%). The entire
advantage was the waiver, not performance. Worse, because the code keyed on the self-reported
follow-up answer rather than `info_legal_status`, 116 registered for-profits used the waiver and
only 522 of 1,215 legal-status nonprofits did.

That was first fixed by judging the exempted group on philanthropic funding raised, which brought
the gap to 6.1 points. **The three-route label makes the question moot:** philanthropic funding is
part of the funding route, so a nonprofit is judged on raising money and a for-profit on earning it,
with neither exempted from anything. **The gap by legal status is now 1.5 points.**

`process.py` prints both that gap and the gap by revenue size on every run, so either one reopening
is visible in the processing output rather than discovered downstream.

**Profit is a category, not a number.** A pull-down: `Negative ROI`, `0% - 5%`, `6% - 10%`,
`11% - 15%`, `16% - 20%`, `More than 20%`, `Unsure`, `Not applicable (we are a nonprofit)`.

### Features: application-stage only

Dropped:

- **404 follow-up columns** (`fu1`–`fu4`). These are the answer, not a clue.
- **7 sparse columns.** `inv_plans_*` is 20–50% populated; `impact_socioecon_group` is 9%.
- **2 identifiers.** `New_External_ID` has no meaning, and `program_id` would let the model match the
  cohort instead of reading the founder.
- **8 programme columns** — region, duration, sector focus, whether it funds, demo day and so on.
  These describe the accelerator, not the venture. Together they fingerprint a single programme,
  which is the cohort leak the year split exists to prevent. And in use every applicant to one
  accelerator shares identical values, so they carry nothing at decision time.

183 remain. We feed all of them and let the model show which matter — that shortlist is also what the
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
