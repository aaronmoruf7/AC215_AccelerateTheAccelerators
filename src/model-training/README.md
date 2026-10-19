# model-training

Trains a ranker on the labelled applications from `data-processor`.

```bash
docker build -t model-training .
docker run --rm -v "$PWD/../../data":/data model-training
# -> /data/models/metrics.json
```

Reads `DATA_DIR` (default `/data/processed`), writes `OUTPUT_DIR` (default `/data/models`).

## Result

| | |
|---|---|
| **test AUC** | **0.679** |
| train AUC | 0.880 |
| train rows | 6,410 (applied 2013–2017) |
| test rows | 3,157 (applied 2018–2019) |
| features | 183 |

**AUC, not accuracy.** The job is to order applicants, not to label them, so the question is how
often the model puts a venture that succeeded above one that did not. 0.50 is a coin flip; 0.679 is
real signal.

⚠️ **It overfits.** Train 0.880 against test 0.679. The test figure is the honest one. Tuning is a
later milestone.

## Does the model go stale?

Our held-out test measures a gap of about a year. In use the gap is closer to seven — GALI ends in
2019 and the tool runs in 2026. So we trained on **2013–2015 only** and scored each later year
separately.

| application year | years after training | n | AUC |
|---|---|---|---|
| 2016 | +1 | 1,881 | 0.666 |
| 2017 | +2 | 2,228 | 0.658 |
| 2018 | +3 | 2,003 | 0.666 |
| 2019 | +4 | 1,154 | **0.673** |

**Flat.** Four years out, performance is unchanged. That does not prove it survives seven, but it is
evidence rather than a hope, and it supports the decision to lean on founder-level features rather
than sector patterns.

## What carries the ranking

```
fins_profit_m1                   +0.0551
info_legal_status                +0.0073
fins_revenues_sincefound         +0.0068
found_name1_born                 +0.0044
fins_revenues_m1                 +0.0041
info_venture_country_hq          +0.0040
fins_pt_employees_m1             +0.0034
fins_ft_employees_m1             +0.0028
found_name1_resides              +0.0019
accel_ben_rank_business_skills   +0.0013
```

⚠️ **One feature dominates, and it is partly circular.** `fins_profit_m1` is profit margin at
application, and it scores seven times higher than anything else. Our label includes "profitable a
year later", and profitable companies tend to stay profitable.

This is not leakage — profit margin is known on the day they apply, so a real deployment would have
it. But it means the model is substantially saying *profitable companies stay profitable* rather than
reading the founder. **Worth training a version without it** to find out what the founder signal
alone is worth.

Founder features do appear — country of birth, country of residence, previous job location — but
below profit and legal status.

## Columns the model is not allowed to see

Beyond the follow-up columns removed in `data-processor`:

```
accepted_initial    what the accelerator decided
accepted_final      ditto
participated        whether the venture finished the programme
```

All three are recorded at or after the accelerator's own decision, so a model meant to inform that
decision cannot use them. `accepted_*` are also empty for every pre-2016 venture, which crashes
binning during the validation split.

## Model

`HistGradientBoostingClassifier` — gradient-boosted trees. Chosen because it handles categorical
columns natively (38 of our 183 are text) and missing values without imputation, both of which this
dataset has a lot of.
