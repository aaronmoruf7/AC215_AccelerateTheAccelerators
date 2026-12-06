# What the ablation found

Six training variants. Raw numbers in `data/models/ablation.json`; each variant's own `metrics.json`
sits beside its model. **Every number below is from the run after the label change described in
section 4**, which replaced the label this project shipped for Milestones 2 and most of 3.

---

## The results

| variant | features | train AUC | test AUC | gap | precision@20% | lift |
|---|---|---|---|---|---|---|
| `baseline` — everything available | 180 | 0.918 | **0.742** | 0.176 | 65.1% | 1.93× |
| `fair` — minus 19 protected characteristics | 161 | 0.916 | 0.739 | 0.177 | 65.6% | **1.95×** |
| `tuned` — fair, regularized harder | 161 | 0.857 | 0.738 | 0.119 | 64.6% | 1.92× |
| `noprofit` — tuned, without `fins_profit_m1` | 160 | 0.840 | 0.738 | 0.103 | 65.1% | 1.93× |
| **`form` — only the 25 fields the form asks** | **25** | 0.793 | 0.714 | **0.079** | 63.9% | 1.90× |
| `form_noprofit` | 24 | 0.793 | 0.715 | 0.078 | 63.4% | 1.88× |

Train 6,019 rows, test 2,982, split on application year at 2017 — never randomly, because a cohort
shares a programme, a year and an economy. Test-set base rate is **33.7%**, so lift is
precision@20% over what reading in arbitrary order gets you.

**`form` is what ships, and it is no longer the best variant.** Under the previous label it was
(0.695 against the baseline's 0.688), and that was convenient rather than load-bearing. It now costs
**0.028 test AUC** against `baseline`. Section 3 is why it ships anyway.

---

## 1. Fairness costs 0.003 AUC

The form does not ask for anything a founder cannot change, so the model is not trained on it
either. Nineteen columns come out: gender, age, country of birth, country of residence and previous
job countries for all three founders, plus the demographic group impacted.

**Test AUC goes from 0.742 to 0.739.** Three thousandths — and `fair` actually has the *highest
lift* of any variant at 1.95×, so on the measure that matches how the queue is read, excluding them
costs nothing at all.

The venture's own country stays in. Where a venture operates is a business fact its founders chose,
and accelerators legitimately run regional programmes. Section 5 revisits whether that holds up.

A note on how this was done, because the first attempt was wrong. The exclusion list was originally
hand-picked from the protected fields that happened to appear in the top-25 importances. That left
`found_name1_age` and `found_name1_job1_country` behind, and they came straight back as the 2nd and
9th most important features — and **gender was missed entirely**. The list is now built by rule
across all three founder slots. *Excluding the features you noticed is not excluding the category.*

## 2. Regularizing still halves the overfitting, and now costs nothing

`tuned` keeps the fair feature set and regularizes harder: shallower trees, 60 samples per leaf
instead of 20, L2 at 10.0 instead of 1.0, and 70% of features considered per split.

**Train 0.916 → 0.857. Test 0.739 → 0.738. Gap 0.177 → 0.119.**

Under the old label this *improved* test AUC. It no longer does — it is a wash to three decimal
places. The gap still closes by a third, which is the point: the model knows less and generalises
the same.

`form` closes it furthest, to **0.079**, the lowest of any variant.

## 3. Twenty-five questions no longer beat 180 columns — and still ship

`form` trains on exactly what the application form collects. **It is third-best on AUC, costing
0.028 against `baseline`.** Under the previous label it was the best variant and this section said
so; that is no longer true and the reason to ship it was never the score.

The other variants expect 160–180 columns. The form asks 25. Serving one of them means scoring a
live application with 135+ values missing on every single request — training-serving skew by
construction, where the model leans on information that is structurally absent in production. A
model that scores 0.742 on complete rows it will never see is worth less than one that scores 0.714
on the rows it actually gets.

So the honest statement is: **shipping `form` costs 0.028 AUC, and buys a model whose inputs exist.**

`form` is what `src/api-service` serves.

---

## 4. The label: rebuilt, after two bugs and one design error

### Where it started

```
label = grew AND (profitable OR nonprofit)
```

Two defects were found and fixed in place, and both are written up in
`src/data-processor/README.md`:

- **The nonprofit waiver.** A venture answering "Not applicable (we are a nonprofit)" cleared the
  second test by construction. Measured: a **12-point** advantage, while those ventures *grew less*.
  The entire gap was the waiver. Replacing it with "raised philanthropic funding" brought it to 6.1.
- **"Unsure" scored as failure.** 566 ventures did not know their margin and all 566 were labelled
  failures, 298 of them despite having grown. Those rows are dropped now, not guessed at.

### The design error neither fix touched

**Growth was measured as a multiple.** Revenue had to at least double. Doubling $1,200 is easy;
doubling $320,000 is not. So the label quietly rewarded being small, and the positive rate fell as
revenue rose:

| revenue at application | positive, old label |
|---|---|
| $0 | 38.0% |
| $1–1k | **50.3%** |
| $1k–10k | 49.5% |
| $10k–50k | 44.1% |
| $50k–200k | 38.3% |
| $200k+ | **34.7%** |

The served model inherited it exactly, and `scripts/score-examples.py` made it visible: a $1,200
hand-weaving business scored **70** while a $320k clinic-software venture with 41 paying customers
scored **49**. The ranking was inverted at the top, which is the only part of a queue a reviewer
reads.

### What it is now

**"Yes" means the venture cleared a real bar on any one of three things, measured against its own
region.** One route is enough.

| route | bar |
|---|---|
| **funding** | outside capital raised by follow-up — equity, debt or philanthropic, never the founder's own money — in the top quarter of its region |
| **revenue** | revenue *gained in dollars*, in the top quarter of its region |
| **jobs** | added 3 or more full-time staff |

The actual bars, from `program_region` at the 75th percentile:

| region | funding bar | revenue-gain bar | share passing |
|---|---|---|---|
| Sub-Saharan Africa | **$23,736** | $30,000 | 41.0% |
| South Asia | $80,000 | $65,460 | 38.6% |
| Latin America & Caribbean | $90,000 | $66,435 | 30.6% |
| North America | **$200,000** | $74,500 | 30.3% |
| Other | $80,000 | $66,750 | 32.9% |

A Nairobi venture needs to raise $24k; a US venture needs $200k. Eight times the bar, because that
is what the top quarter of each market actually did.

**2,945 of 9,001 ventures are positive (33%)** — 1,026 via funding, 1,129 via revenue, 1,870 via
jobs, with overlap.

### Why three routes and not just funding

Accelerators track follow-on funding, survival and revenue growth, so all three belong. But the
operative reason is that a funding-only label mostly measures **which ventures can reach capital at
all**, which is a fact about a market rather than about a venture. Measured, funding-only at the same
regional quantile gives test AUC 0.833 and a 3.13× lift — far better numbers — on an 11.4% positive
rate, and it is the wrong label for the same reason section 4's rejected option was.

### Why regional and not one global figure

A single global bar was measured at three levels. The $50k version scored the best AUC of anything
tried, **0.859**, and is unusable:

| | old label | global $50k bar |
|---|---|---|
| USA | 26.5% | **35.2%** |
| Kenya | 56.6% | 10.0% |
| Uganda | 59.4% | 7.8% |
| **Nigeria** | 57.2% | **4.4%** |

A US venture is **8× more likely** to clear $50k than a Nigerian one. On a dataset about
emerging-market entrepreneurship that label ranks Nigerian founders last. The AUC rose because "can
this founder reach capital" is an easier question than "is this venture any good", and
`info_venture_country_hq` plus prior equity answer most of it.

### What the change bought

| | old label | new label |
|---|---|---|
| test AUC (`form`) | 0.695 | **0.714** |
| lift at top 20% | 1.56× | **1.90×** |
| overfitting gap | 0.101 | **0.079** |
| gap by legal status | 6.1 pts | **1.5 pts** |
| country spread (5 countries) | 32.9 pts | **9.6 pts** |
| worked examples | $0 nonprofit ranked **1st** | $320k venture ranked **1st** |

The three worked examples now read 61 / 56 / 28 — Clinic Records Co, Solar Kiosk Collective, Seed
Share Trust — and `score-examples.py` asserts the ordering rather than leaving it to be noticed.

### Where the bar was set, and why not stricter

The quantile was measured at four levels before being set:

| bar | positive | test AUC | lift | country spread |
|---|---|---|---|---|
| top 40% (q60) | 41.1% | 0.707 | 1.71× | **8.0 pts** |
| **top 25% (q75)** | 32.7% | **0.714** | **1.90×** | 9.6 pts |
| top 15% (q85) | 27.6% | 0.701 | 1.89× | 12.7 pts |
| top 10% (q90) | 25.4% | 0.695 | 1.87× | 15.2 pts |

**q75 is the peak on both AUC and lift.** Past it both fall and the country spread climbs — because
the stricter the bar, the more it selects for access to capital, which is the same failure as the
global $50k version. The ceiling is real and this is where it is.

### What this trade cost

The slope by revenue did not flatten. It **reversed, and steepened**:

| revenue at application | old label | new label |
|---|---|---|
| $0 | 38.0% | 27.1% |
| $1–1k | 50.3% | 23.2% |
| $1k–10k | 49.5% | 29.1% |
| $10k–50k | 44.1% | 35.5% |
| $50k–200k | 38.3% | 46.9% |
| $200k+ | 34.7% | **61.7%** |

From a 15.7-point spread favouring small ventures to a 38.6-point spread favouring large ones. Larger
ventures clear absolute bars more easily, and whether that is signal or bias is a **product
judgement, not something the data settles**: if a venture with $320k of revenue really is more likely
to raise $200k next year, the model should say so. What can be said is that the direction is now the
one a reviewer would expect, and the previous direction was an artifact of dividing.

`process.py` prints both gaps — legal status and revenue size — on every run, so either reopening is
visible in the processing output rather than discovered downstream.

### The knobs, and what is still open

`LABEL_QUANTILE`, `JOBS_ADDED_BAR` and `LABEL_ROUTES` are named constants at the top of
`process.py`, so each can be turned and a route can be removed to see what it was carrying. Open
questions for Milestone 4:

- **The jobs route is a flat bar of 3** everywhere, while the other two are regional. Not yet
  measured regionally.
- **`program_region` is coarse** — five buckets. A per-country bar would be truer to "its own
  market" but slices too thin to set a quantile from in most countries.
- **The regional quantile flattens geography partly by construction.** Setting each region's bar at
  its own 75th percentile makes the pass rates similar by arithmetic. That is a defensible
  assumption — we rank within a market, not across the world — but it is an assumption, and some of
  the 9.6-point country spread is the method rather than a finding.

---

## 5. Smaller things worth saying out loud

**The strongest feature is now prior fundraising, and that is the old problem in a new costume.**
`form`'s permutation importances:

```
inv_outequity_sincefound           +0.0286
fins_revenues_sincefound           +0.0282
info_venture_country_hq            +0.0243
info_has_website                   +0.0163
fins_ft_employees_m1               +0.0110
info_sector                        +0.0097
inv_ownmoney_sincefound            +0.0072
found_name2_education              +0.0052
fins_revenues_m1                   +0.0043
inv_totaldebt_m1                   +0.0037
```

Outside equity raised **since founding** leads. The label's funding route asks whether a venture
raised money in the following year, so the model's best predictor of raising money is having raised
money. That is the same autocorrelation `fins_profit_m1` had under the old label — profit at
baseline predicting profit at follow-up — relocated rather than removed. It is not leakage: a live
applicant can answer it. But it does mean a founder who has never raised starts behind, which is
worth saying to a reviewer out loud.

**`fins_profit_m1` has stopped mattering.** It was the single strongest feature at +0.0665 and is now
outside the top ten. `form_noprofit` scores 0.715 against `form`'s 0.714 — removing it is free, where
it used to cost 0.019. The explanation is simply that the label no longer mentions profit.

The TF's original ask was to drop it. Under the old label that cost real accuracy and the answer was
"here is what it costs". Under the new one it costs nothing, and `noprofit` and `form_noprofit` exist
as evidence rather than as argument.

**`info_venture_country_hq` is still third at +0.0243.** Lower than the +0.0335 it carried before,
and the regional bars are why — but it has not gone away. Some of what remains is real (sectors and
capital markets differ by country) and some is the residue of a label that had to be normalised
regionally in the first place.

**The decay curve is still flat.** Trained on 2013–2015 only, `form` scores 0.701 / 0.668 / 0.692 /
0.694 on 2016 / 2017 / 2018 / 2019. Not going stale year on year. That says nothing about the
seven-year gap to 2026, but it rules out fast decay.

**precision@k is reported alongside AUC.** `train.py` computes it at k = 5/10/20/30%, and it is in
every variant's `metrics.json` and W&B summary. For the shipped model:

| k | applications read | good ones found | precision | lift |
|---|---|---|---|---|
| top 5% | 149 | 112 | 75.2% | 2.23× |
| top 10% | 298 | 208 | 69.8% | 2.07× |
| top 20% | 596 | 381 | 63.9% | 1.90× |
| top 30% | 895 | 494 | 55.2% | 1.64× |

A reviewer reading the top 20% finds about **1.9× more good ventures for the same number of
interviews**. Note that raw precision fell against the old label (67.3% → 63.9%) while lift rose
sharply (1.56× → 1.90×): the base rate dropped from 43.2% to 33.7%, and precision tracks the base
rate. Lift is the comparison that survives a change of label; precision on its own does not.

**`info_target_margin` is blank for about a third of rows**, so its importance is fragile.

**Cold start is about 18 seconds** on the API, almost all of it importing scikit-learn and unpickling.
On Cloud Run that is the wait on the first request after an idle period; `--min-instances=1` removes
it and bills idle time.
