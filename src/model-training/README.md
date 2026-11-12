# model-training

Trains the ranker on the labelled applications from `data-processor`.

```bash
# one variant
DATA_DIR=../../data/processed OUTPUT_DIR=../../data/models python train.py --variant form

# all six, with the comparison table at the end
DATA_DIR=../../data/processed OUTPUT_DIR=../../data/models python train.py --all
```

Or in a container, which is the same image Vertex AI runs:

```bash
docker build -t model-training .
docker run --rm -v "$PWD/../../data":/data model-training
```

Reads `DATA_DIR` (default `/data/processed`), writes `OUTPUT_DIR` (default `/data/models`). Each
variant gets its own folder with `model.joblib` and `metrics.json`; `--all` also writes
`ablation.json`.

## Six variants, because each one measures a single decision

| variant | what it changes | features | test AUC | gap | p@20% |
|---|---|---|---|---|---|
| `baseline` | everything available | 180 | **0.742** | 0.176 | 65.1% |
| `fair` | minus 19 protected characteristics | 161 | 0.739 | 0.177 | 65.6% |
| `tuned` | fair, regularized harder | 161 | 0.738 | 0.119 | 64.6% |
| `noprofit` | tuned, minus `fins_profit_m1` | 160 | 0.738 | 0.103 | 65.1% |
| **`form`** | **only the 25 fields the form asks** | **25** | 0.714 | **0.079** | 63.9% |
| `form_noprofit` | form, minus `fins_profit_m1` | 24 | 0.715 | 0.078 | 63.4% |

Change one thing, measure, repeat — so every decision has a number attached rather than an opinion.
Full reasoning in [`docs/model-findings.md`](../../docs/model-findings.md).

## What ships

**`form`.** `src/api-service` serves it and nothing else.

| | |
|---|---|
| test AUC | 0.714 |
| train AUC | 0.793 |
| gap | **0.079** — the lowest of any variant |
| precision@20% | **63.9%**, a **1.90× lift** on a 33.7% base rate |
| features | 25 |
| train rows | 6,019 (applied 2013–2017) |
| test rows | 2,982 (applied 2018–2019) |

**It is not the best variant, and it ships anyway.** `baseline` scores 0.742. The other variants
expect 160–180 columns and the application form asks 25, so serving one of them means scoring every
live request with 135+ values missing — training-serving skew by construction, where the model leans
on information that is structurally absent in production. A model scoring 0.742 on complete rows it
will never see is worth less than one scoring 0.714 on the rows it actually gets.

Shipping `form` costs **0.028 AUC** and buys a model whose inputs exist. Under the previous label it
happened to be the best variant too; that was convenient, not the reason.

**Two measures, because AUC alone is the wrong question.** AUC asks how often the model puts a
venture that succeeded above one that did not — a random pair. No reviewer works that way: they read
from the top until their interview slots run out. So `train.py` also reports **precision@k**:

| k | precision | lift |
|---|---|---|
| top 5% | 75.2% | 2.23× |
| top 10% | 69.8% | 2.07× |
| top 20% | 63.9% | 1.90× |
| top 30% | 55.2% | 1.64× |

## Protected characteristics are not in the model

The form does not ask for anything a founder cannot change, so the model is not trained on it.
Nineteen columns are excluded by rule across all three founder slots: gender, age, country of birth,
country of residence and previous job countries, plus the demographic group impacted.

`form` reaches this a second way — it is a **whitelist** of the 25 fields the form collects, so a
protected column cannot reappear by accident even if one is added upstream.

**It costs 0.003 test AUC.** 0.742 to 0.739 between `baseline` and `fair` — and `fair` has the
*highest lift of any variant* at 1.95×, so on the measure that matches how a queue is read,
excluding them costs nothing at all.

The venture's own country (`info_venture_country_hq`) stays in: where a venture operates is a
business fact its founders chose, and accelerators legitimately run regional programmes. Section 5
of `docs/model-findings.md` revisits whether that holds up — it is carrying more than it should, for
a reason that traces back to the label.

## What carries the ranking

Permutation importance on the held-out test set, `form`:

```
inv_outequity_sincefound         +0.0286
fins_revenues_sincefound         +0.0282
info_venture_country_hq          +0.0243
info_has_website                 +0.0163
fins_ft_employees_m1             +0.0110
info_sector                      +0.0097
inv_ownmoney_sincefound          +0.0072
found_name2_education            +0.0052
fins_revenues_m1                 +0.0043
inv_totaldebt_m1                 +0.0037
```

**No *protected* characteristic appears**, because none is in the feature set. One founder
attribute does: `found_name2_education`, at +0.0052. Education is a founder characteristic but not a
protected one — unlike a birthplace it is something a founder can go and change, and the application
form asks for it — so it stays. Worth knowing it is in there rather than claiming the model reads
nothing about the people.

**The strongest feature is prior fundraising, and that is the previous problem in a new costume.**
`inv_outequity_sincefound` — outside equity raised since founding — leads. The label's funding route
asks whether a venture raised money in the following year, so the model's best predictor of raising
money is *having raised money*. Not leakage, since a live applicant can answer it. But it does mean a
founder who has never raised starts behind, and that is worth saying to a reviewer out loud.

**`fins_profit_m1` has stopped mattering.** Under the previous label it was the single strongest
feature at +0.0665, four times the next one, and it is now outside the top ten. `form_noprofit`
scores **0.715 against `form`'s 0.714** — removing it is free, where it used to cost 0.019. The
reason is simply that the label no longer mentions profit.

The TF's original ask was to drop that feature. Under the old label doing so cost real accuracy and
the answer was "here is what it costs"; under the new one it costs nothing, and `noprofit` and
`form_noprofit` stand as evidence rather than as argument.

A note on reading these numbers: permutation importance measures a feature's **unique** contribution.
Correlated features each score low because either can stand in for the other, so a high score means
*irreplaceable*, not *dominant*.

## Does the model go stale?

The held-out test measures a gap of about a year. In use the gap is closer to seven — GALI ends in
2019 and the tool runs in 2026. So train on **2013–2015 only** and score each later year separately:

| application year | years after training | AUC |
|---|---|---|
| 2016 | +1 | 0.701 |
| 2017 | +2 | 0.668 |
| 2018 | +3 | 0.692 |
| 2019 | +4 | 0.694 |

**Flat.** Four years out, performance is unchanged. That does not prove it survives seven, and the
honest answer to a TF is that it cannot — but it rules out fast year-on-year decay.

## Columns the model is not allowed to see

Beyond the follow-up columns `data-processor` removes:

```
accepted_initial    what the accelerator decided
accepted_final      ditto
participated        whether the venture finished the programme
```

All three are recorded at or after the accelerator's own decision, so a model meant to *inform* that
decision cannot use them.

## Experiment tracking and remote training

Every run logs to **Weights & Biases** — settings, scores, dropped features, the decay curve, the
feature table, and now `precision_at_20pct` and `lift_at_20pct` in the run summary, so the comparison
table can be sorted by the measure that matches use.

**Training never depends on the tracker.** With no `WANDB_API_KEY` set, `train.py` prints
`(no WANDB_API_KEY -- tracking skipped, training continues)` and trains anyway — which is what lets
the Vertex job and the pipeline run whether or not a key is present. `WANDB_MODE=offline` records
locally without a key, for `wandb sync` later.

`submit_vertex.py --variant form` runs the same container on **Vertex AI**, so training does not need
anyone's laptop awake. See [How to reproduce a training run](../../README.md#how-to-reproduce-a-training-run).

## Model

`HistGradientBoostingClassifier` — gradient-boosted trees. Chosen because it handles categorical
columns natively and missing values without imputation, both of which a survey has a lot of. Test
categories are aligned to the training categories explicitly, because an unseen category in the test
split would otherwise be encoded as a different value than the one the model learned.
