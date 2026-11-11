# What the ablation found

Six training variants. Raw numbers in `data/models/ablation.json`; each variant's own `metrics.json`
sits beside its model. Numbers below are from the run after the label fix described in section 4.

Three of these are good news. The fourth is a product problem we half-solved, and the open half is
written down here rather than hidden.

---

## The results

| variant | features | train AUC | test AUC | gap | precision@20% | lift |
|---|---|---|---|---|---|---|
| `baseline` — what MS2 shipped | 180 | 0.874 | 0.688 | 0.185 | 63.9% | 1.48× |
| `fair` — minus 19 protected characteristics | 161 | 0.893 | 0.687 | 0.206 | 64.6% | 1.50× |
| `tuned` — fair, regularized harder | 161 | 0.795 | 0.692 | 0.103 | 66.1% | 1.53× |
| `noprofit` — tuned, without `fins_profit_m1` | 160 | 0.821 | 0.675 | 0.146 | 61.2% | 1.42× |
| **`form` — only the 25 fields the form asks** | **25** | 0.796 | **0.695** | **0.101** | **67.3%** | **1.56×** |
| `form_noprofit` | 24 | 0.765 | 0.676 | 0.089 | 63.6% | 1.47× |

Test-set base rate is 43.2%, so lift is precision@20% over what reading in arbitrary order gets
you. The two measures agree on the ordering of all six variants, which is worth knowing: the
feature-set decisions were made on AUC, and none of them would have been made differently on the
measure that matches how the tool is used.

Train 6,019 rows, test 2,982, split on application year at 2017 — never randomly, because a cohort
shares a programme, a year and an economy.

---

## 1. Fairness cost 0.001 AUC

The form does not ask for anything a founder cannot change, so the model is not trained on it
either. Nineteen columns came out: gender, age, country of birth, country of residence and previous
job countries for all three founders, plus the demographic group impacted.

**Test AUC went from 0.688 to 0.687.** One thousandth.

The venture's own country stays in. Where a venture operates is a business fact its founders chose,
and accelerators legitimately run regional programmes. Section 5 revisits whether that holds up.

A note on how this was done, because the first attempt was wrong. The exclusion list was originally
hand-picked from the five protected fields that happened to appear in the top-25 importances. That
left `found_name1_age` and `found_name1_job1_country` behind, and they came straight back as the 2nd
and 9th most important features — and **gender was missed entirely**. The list is now built by rule
across all three founder slots. *Excluding the features you noticed is not excluding the category.*

## 2. Regularizing beat the baseline and nearly halved the overfitting

`tuned` keeps the fair feature set and regularizes harder: shallower trees, 60 samples per leaf
instead of 20, L2 at 10.0 instead of 1.0, and 70% of features considered per split.

**Train 0.893 → 0.795. Test 0.687 → 0.692. Gap 0.206 → 0.103.**

So the TF's two asks — regularize, and drop `fins_profit_m1` — are answered: regularizing halves the
gap and slightly *improves* test AUC. The model knows less and generalises better, which is the
whole point.

## 3. Twenty-five questions beat 180 columns

`form` trains on exactly what the application form collects. It is the best variant: **0.695 test
AUC, the lowest gap among the full-feature models, and 25 features.**

This had to be done regardless of the numbers. The other variants expect 160–180 columns, and the
form asks 25, so serving one of them means scoring a row with 135+ values missing on every request
— training-serving skew by construction. That it also turned out to be the *best* model is a bonus.

`form` is what `src/api-service` serves.

---

## 4. The label: one defect found and fixed, one still open

### What was wrong

The label was:

```
label = grew AND (profitable OR nonprofit)
```

A nonprofit satisfied the second condition **automatically** — the waiver keyed on the follow-up
answer "Not applicable (we are a nonprofit)". A for-profit had to grow *and* be profitable. In
effect the label read "grew AND did not report a loss."

Measured: for-profits 38.5% positive, nonprofits 50.5%. Growth alone was 64.5% vs 59.8% — so the
**entire 12-point gap was the waiver, not performance.** Worse, because it keyed on a self-reported
follow-up answer rather than `info_legal_status`, 116 registered for-profits used it and only 522 of
1,215 legal-status nonprofits did.

### The fix

Judge the exempted ventures by a yardstick that applies to them: philanthropic funding raised
(`fu1inv_philan_m1`), populated for all 725 of them. A nonprofit now has to raise to pass, the way a
for-profit has to earn.

- Legal-status gap **12.0 → 6.1 points**
- 280 ventures that passed on the waiver now fail
- `"Not applicable (nonprofit)"` fell to 38.9% positive, below the 40.5% average

`process.py` prints the gap on every run, so a regression is visible rather than silent.

A second defect surfaced while auditing: **566 rows answered "Unsure" on margin and were all
labelled failures**, 298 of them despite having grown. Not knowing your margin is not evidence of
failure. Those rows are dropped.

Fairer turned out to be better: every variant improved, and fairness now costs 0.001 AUC instead of
0.003.

### What the fix did not solve

`scripts/score-examples.py` reproduces the ranking claim — it loads the same bundle the API loads
and calls the same `Scorer`, so this is checkable rather than a one-off container run:

| venture | revenue | staff | score |
|---|---|---|---|
| Seed Share Trust — nonprofit | $0 | 1 | **67** |
| Solar Kiosk Collective | $48k | 4 FT + 6 PT | 60 |
| Clinic Records Co | $320k | 19 | 54 |

**The inversion survived the fix.** The $0 nonprofit still outranks the $320k venture.

The cause is the other half of the label: **growth is measured relatively.** Positive rate by
revenue at application:

| revenue at application | positive |
|---|---|
| $0 | 36.7% |
| $1–1k | 50.5% |
| $1k–10k | 48.5% |
| $10k–50k | 43.4% |
| $50k–200k | 39.6% |
| $200k+ | 33.6% |

Doubling $320k is genuinely harder than doubling $1k, so larger ventures fail our own yardstick more
often. The model learns that faithfully. It is not a bug in the code; it is the definition.

### What accelerators actually measure

Checked against published guidance rather than assumed. Accelerators track three financial outcomes:
**follow-on funding, survival, and revenue growth** — and follow-on funding is the most closely
watched, because an exit takes 7–10 years and nobody can wait for it. Team and rate of progress rank
above traction in selection; YC and Techstars both accept ventures with zero revenue, so there is no
size floor in practice.

GALI carries all three outcomes, including follow-on equity, debt and philanthropic funding at
follow-up.

### The experiment, and why it is not shipped

A scratchpad comparison (not in the pipeline) trained the `form` feature set against candidate
labels:

| label | positive | test AUC | precision@20% | lift | country spread |
|---|---|---|---|---|---|
| current (grew & sustained) | 33.4% | 0.710 | 57.8% | 1.68× | 36pt |
| raised anything | 48.4% | 0.696 | 76.7% | 1.55× | **15pt** |
| raised ≥ $25k | 23.6% | 0.833 | 64.5% | 2.67× | 34pt |
| raised ≥ $50k | 17.4% | **0.859** | 55.9% | **3.06×** | 30pt |
| raised ≥ $100k | 11.9% | 0.869 | 41.8% | 3.29× | 24pt |

The ≥ $50k bar looks like a large win — until you look at who clears it:

| | current label | ≥ $50k |
|---|---|---|
| USA | 18.6% | **34.3%** |
| Kenya | 50.1% | 10.0% |
| Uganda | 54.2% | 7.6% |
| **Nigeria** | 49.1% | **4.2%** |

A US venture is **8× more likely** to clear a $50k bar than a Nigerian one, and ventures above $200k
revenue are 4.5× more likely than ventures at $1–10k. The AUC did not rise because the model got
better at spotting good ventures; it rose because "does this founder have access to capital" is an
easier question, and `info_venture_country_hq` plus "has raised equity before" (13.1% → 40.8%)
answer most of it.

**On a dataset about emerging-market entrepreneurship, that label would rank Nigerian founders
last.** The general finding: *the more financially meaningful the bar, the more it measures access
to capital rather than the venture.*

### Where this leaves it

Not an MS3 decision — MS3 grades infrastructure, and the shipped label is documented and defensible.
The open options for MS4:

**A. A local bar.** Keep a meaningful funding threshold but set it per country or region. $50k in
Lagos is not $50k in San Francisco. Keeps the bar real and removes the geography artefact.

**B. Keep relative growth, disclose it.** Defensible if the programme is explicitly early-stage.
What ships today.

**C. Absolute outcome.** Rejected: it mostly re-predicts who was already biggest, which a reviewer
can read off the form without a model.

**Recommendation: A, after MS3, with the stage question put to a practising reviewer first.**

---

## 5. Smaller things worth saying out loud

**`info_venture_country_hq` is carrying a lot, and we now know why.** +0.034 in `form`, and +0.070
in `form_noprofit` where it becomes the single most important feature. Under the current label it
runs *backwards* from the usual worry — US ventures are 24.6% positive against Uganda's 58.6% — but
that is not a finding about Uganda. Ventures there start smaller, and small ventures double more
easily. The country feature is largely the relative-growth defect wearing a costume. Fixing the
label is the right lever; dropping the feature would only hide it.

**We now measure the thing the product is used for.** `metrics.json` used to report AUC alone, which
asks how often the model ranks a random good venture above a random bad one. No reviewer uses it
that way — they read the top of the queue until their interview slots run out and never see the
rest. `train.py` now also reports **precision@k** at k = 5%, 10%, 20% and 30%, against the base
rate, and `precision_at_k` is in every variant's `metrics.json` and W&B summary.

For the shipped `form` model on the held-out test set, base rate 43.2%:

| k | applications read | good ones found | precision | lift |
|---|---|---|---|---|
| top 5% | 149 | 107 | 71.8% | 1.66× |
| top 10% | 298 | 211 | 70.8% | 1.64× |
| top 20% | 596 | 401 | 67.3% | 1.56× |
| top 30% | 895 | 567 | 63.3% | 1.47× |

So a reviewer who reads our top 20% instead of reading in arbitrary order finds about **1.6× more
good ventures for the same number of interviews**. That is the claim the product actually makes, and
it is a more useful sentence than "AUC 0.695".

The curve also falls as k grows, which is the right shape — the model is most confident at the very
top. The flat stretch between 5% and 10% says the first 150 and the first 300 are about equally
good, so a reviewer with 300 slots loses little per interview by using all of them.

Note for anyone comparing against earlier drafts: a scratchpad experiment quoted 57.8% at k=20%.
That run used a different candidate label with a 33.4% base rate, so it is not comparable to the
numbers above, which come from the shipped label.

**`fins_profit_m1` is the strongest feature at +0.067, four times the next one.** It is a form field
— profit margin in the prior year — so a live applicant can answer it, and it is not leakage. It is
autocorrelation: the label measures profit at follow-up, the feature is profit at baseline.
Removing it costs 0.695 → 0.676, about 0.02, and the signal does not vanish so much as migrate:
country doubles to +0.070, and revenue, outside equity and own money all roughly double. Permutation
importance measures a feature's *unique* contribution, so `fins_profit_m1` scored high for being
irreplaceable rather than dominant.

**`info_target_margin` is blank for about a third of rows**, so its importance is fragile.

**The decay curve is flat.** Trained on 2013–2015 only, `form` scores 0.674 / 0.664 / 0.676 / 0.669
on 2016 / 2017 / 2018 / 2019. It is not going stale year on year. That does not tell us about the
seven-year gap to 2026, but it does rule out fast decay.

**Cold start is about 18 seconds**, almost all of it importing scikit-learn and unpickling. On Cloud
Run that is the wait on the first request after an idle period; `--min-instances=1` removes it and
bills idle time.
