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
| `baseline` | everything available | 180 | 0.688 | 0.185 | 63.9% |
| `fair` | minus 19 protected characteristics | 161 | 0.687 | 0.206 | 64.6% |
| `tuned` | fair, regularized harder | 161 | 0.692 | 0.103 | 66.1% |
| `noprofit` | tuned, minus `fins_profit_m1` | 160 | 0.675 | 0.146 | 61.2% |
| **`form`** | **only the 25 fields the form asks** | **25** | **0.695** | **0.101** | **67.3%** |
| `form_noprofit` | form, minus `fins_profit_m1` | 24 | 0.676 | 0.089 | 63.6% |

Change one thing, measure, repeat — so every decision has a number attached rather than an opinion.
Full reasoning in [`docs/model-findings.md`](../../docs/model-findings.md).

## What ships

**`form`.** `src/api-service` serves it and nothing else.

| | |
|---|---|
| test AUC | **0.695** |
| train AUC | 0.796 |
| gap | 0.101 |
| precision@20% | **67.3%**, a **1.56× lift** on a 43.2% base rate |
| features | 25 |
| train rows | 6,019 (applied 2013–2017) |
| test rows | 2,982 (applied 2018–2019) |

`form` had to be built regardless of its score. The other variants expect 160–180 columns and the
application form asks 25, so serving one of them means scoring every live request with 135+ values
missing — training-serving skew by construction. That it is also the *best* variant was a bonus.

**Two measures, because AUC alone is the wrong question.** AUC asks how often the model puts a
venture that succeeded above one that did not — a random pair. No reviewer works that way: they read
from the top until their interview slots run out. So `train.py` also reports **precision@k**:

| k | precision | lift |
|---|---|---|
| top 5% | 71.8% | 1.66× |
| top 10% | 70.8% | 1.64× |
| top 20% | 67.3% | 1.56× |
| top 30% | 63.3% | 1.47× |

## Protected characteristics are not in the model

The form does not ask for anything a founder cannot change, so the model is not trained on it.
Nineteen columns are excluded by rule across all three founder slots: gender, age, country of birth,
country of residence and previous job countries, plus the demographic group impacted.

`form` reaches this a second way — it is a **whitelist** of the 25 fields the form collects, so a
protected column cannot reappear by accident even if one is added upstream.

**It cost 0.001 test AUC.** 0.688 to 0.687 between `baseline` and `fair`.

The venture's own country (`info_venture_country_hq`) stays in: where a venture operates is a
business fact its founders chose, and accelerators legitimately run regional programmes. Section 5
of `docs/model-findings.md` revisits whether that holds up — it is carrying more than it should, for
a reason that traces back to the label.

## What carries the ranking

Permutation importance on the held-out test set, `form`:

```
fins_profit_m1                   +0.0665
info_venture_country_hq          +0.0335
fins_revenues_sincefound         +0.0087
fins_revenues_m1                 +0.0083
fins_ft_employees_m1             +0.0061
fins_pt_employees_m1             +0.0052
inv_outequity_sincefound         +0.0049
info_legal_status                +0.0045
inv_ownmoney_sincefound          +0.0028
info_target_margin               +0.0020
```

Every one is a business fact. No founder characteristic appears, because none is in the feature set.

**`fins_profit_m1` dominates at four times the next feature.** Profit margin in the prior year. It is
a form field, so a live applicant can answer it — **not leakage**. It is autocorrelation: the label
measures profit at follow-up and the feature is profit at baseline, and profitable companies tend to
stay profitable.

Removing it costs 0.695 → 0.676, and the signal does not vanish so much as migrate: country doubles
to +0.070, and revenue, outside equity and own money all roughly double. That is why `noprofit`
exists as a variant rather than as a replacement.

A note on reading these numbers: permutation importance measures a feature's **unique** contribution.
Correlated features each score low because either can stand in for the other, so a high score means
*irreplaceable*, not *dominant*.

## Does the model go stale?

The held-out test measures a gap of about a year. In use the gap is closer to seven — GALI ends in
2019 and the tool runs in 2026. So train on **2013–2015 only** and score each later year separately:

| application year | years after training | AUC |
|---|---|---|
| 2016 | +1 | 0.674 |
| 2017 | +2 | 0.664 |
| 2018 | +3 | 0.676 |
| 2019 | +4 | 0.669 |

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
