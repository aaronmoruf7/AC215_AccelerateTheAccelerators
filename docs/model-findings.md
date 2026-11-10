# What the ablation found

Six training variants, run 2026-11-09. Raw numbers in `data/models/ablation.json`; each variant's
own `metrics.json` sits beside its model.

Two of these are good news. One is a problem with the product, not with the code, and it needs a
decision before the queue is shown to anyone.

---

## The results

| variant | features | train AUC | test AUC | gap |
|---|---|---|---|---|
| `baseline` — what MS2 shipped | 180 | 0.880 | 0.679 | 0.201 |
| `fair` — minus 19 protected characteristics | 161 | 0.873 | 0.676 | 0.197 |
| `tuned` — fair, regularized harder | 161 | 0.797 | 0.682 | 0.114 |
| `noprofit` — tuned, without `fins_profit_m1` | 160 | 0.807 | 0.667 | 0.140 |
| **`form` — only the 25 fields the form asks** | **25** | 0.801 | **0.688** | **0.112** |
| `form_noprofit` | 24 | 0.766 | 0.673 | 0.093 |

---

## 1. Fairness cost 0.003 AUC

The form does not ask for anything a founder cannot change, so the model is not trained on it
either. Nineteen columns came out: gender, age, country of birth, country of residence and previous
job countries for all three founders, plus the demographic group impacted.

**Test AUC went from 0.679 to 0.676.** Three thousandths.

The venture's own country stays in. Where a venture operates is a business fact its founders chose,
and accelerators legitimately run regional programmes.

A note on how this was done, because the first attempt was wrong. The exclusion list was originally
hand-picked from the five protected fields that happened to appear in the top-25 importances. That
left `found_name1_age` and `found_name1_job1_country` behind, and they came straight back as the 2nd
and 9th most important features — and **gender was missed entirely**. The list is now built by rule
across all three founder slots. *Excluding the features you noticed is not excluding the category.*

## 2. Regularizing beat the baseline and halved the overfitting

`tuned` keeps the fair feature set and regularizes harder: shallower trees, 60 samples per leaf
instead of 20, L2 at 10.0 instead of 1.0, and 70% of features considered per split.

**Train 0.880 → 0.797. Test 0.679 → 0.682. Gap 0.201 → 0.114.**

So the TF's two asks — regularize, and drop `fins_profit_m1` — are answered: regularizing closes
almost half the gap and slightly *improves* test AUC. The model knows less and generalises better,
which is the whole point.

## 3. Twenty-five questions beat 180 columns

`form` trains on exactly what the application form collects. It is the best variant: **0.688 test
AUC, the lowest gap, and 25 features.**

This had to be done regardless of the numbers. The other variants expect 160–180 columns, and the
form asks 25, so serving one of them means scoring a row with 135+ values missing on every request
— training-serving skew by construction. That it also turned out to be the *best* model is a bonus.

`form` is what `src/api-service` serves.

---

## 4. The problem: the label makes nonprofits easier to rank highly

This is the one that matters.

### The label

From `src/data-processor/process.py`:

```
label = grew AND (profitable OR nonprofit)
```

- **grew** — revenue at least doubled, or full-time headcount increased
- **profitable** — a positive profit margin at the first follow-up
- **nonprofit** — the follow-up profit field reads "Not applicable (we are a nonprofit)"

A nonprofit satisfies the second condition **automatically**. It only has to grow. A for-profit has
to grow *and* be profitable.

### What that does

| | n | positive rate |
|---|---|---|
| For-profit company | 5,018 | **37.8%** |
| Nonprofit | 765 | **50.2%** |
| Other | 428 | 41.8% |
| Undecided | 193 | 33.2% |

A 12-point gap. The model learns it faithfully, because it is really there in the data — but it is
**an artifact of how we wrote the label, not a fact about the world.** Nonprofits are not 12 points
more likely to succeed; they are 12 points more likely to clear a bar we set lower for them.

### It is visible in the API right now

Three applications submitted to the running service:

| venture | revenue | staff | ROI reported | score |
|---|---|---|---|---|
| Seed Share Trust — nonprofit | $0 | 1 | Not applicable (nonprofit) | **66** |
| Solar Kiosk Collective | $48k | 4 FT + 6 PT | 0% – 5% | 43 |
| Clinic Records Co | $320k | 19 | More than 20% | 41 |

The $0-revenue nonprofit outranks the $320k venture with 19 staff. **No reviewer will accept that**,
and nobody should have to.

### And it explains `fins_profit_m1`'s 7× importance

| `fins_profit_m1` at application | n | positive rate |
|---|---|---|
| Negative ROI (lost money in year prior) | 1,688 | **21.0%** |
| 0% – 5% | 1,590 | 41.8% |
| Not applicable (we are a nonprofit) | 667 | 43.8% |
| Unsure | 605 | 37.2% |
| 6% – 10% | 439 | 55.1% |
| 11% – 15% | 301 | 55.1% |
| 16% – 20% | 352 | 56.2% |
| More than 20% | 566 | 55.7% |

A 34-point spread, from 21% to 56%. The field is the best available predictor of *being profitable
at follow-up* — which is **half the label by definition**. "Partly circular" was the right
instinct; this is the mechanism.

Three of the nine options are ways of not answering (`Unsure`, `Not applicable`, blank), and the
model can split on each. Part of that importance is the model learning from *who declines to
answer*.

### Three options

**A. Make the label symmetric.** Require growth *and* a real financial condition of nonprofits too
— covering costs, say, which `info_financial_goals` already distinguishes. The most honest fix and
the most work: `process.py` changes, everything retrains, and the numbers above all move.

**B. Rank within legal status.** Keep the label and compare for-profits against for-profits,
nonprofits against nonprofits. Cheap, and arguably what a reviewer wants anyway — but it means the
queue is two queues.

**C. Ship it and say so.** `form` as it stands, with this document in front of it, and the
asymmetry stated at the presentation.

**Recommendation: C for MS3, A for MS4.** It is Monday and MS3 is due Thursday; changing the label
now re-runs every number in this file and in the deck. And *finding* this is worth more marks than
hiding it — the TF asked us to be exact, and "our label is easier for nonprofits to satisfy, here is
the 12-point gap it creates, here is the fix and when we are doing it" is a far stronger answer than
a clean 0.688.

---

## 5. Smaller things worth saying out loud

**`info_venture_country_hq` is carrying a lot.** +0.031 in `form`, and +0.063 in `form_noprofit`
where it becomes the single most important feature. Not a protected characteristic — the founders
chose where to base the venture — but a model leaning that hard on country deserves a sentence in
front of a reviewer, and a look at whether it is a proxy for the local economy rather than the
venture.

**`info_target_margin` is blank for about a third of rows**, so its importance is fragile.

**The decay curve is flat**, which is the good news nobody asked for: trained on 2013–2015 only, the
model scores 0.677 / 0.667 / 0.679 / 0.675 on 2016 / 2017 / 2018 / 2019. It is not going stale year
on year. That does not tell us about the seven-year gap to 2026, but it does rule out fast decay.

**Cold start is about 20 seconds**, almost all of it importing scikit-learn and unpickling. On Cloud
Run that is the wait on the first request after an idle period.
