# Which models are allowed to be deployed

MS5 asks for "validation checks to ensure only models meeting performance
thresholds are deployed", and for the metrics and thresholds to be documented.
This is that document.

## The rule

**A model is fit to deploy if its test AUC is at least 0.65.**

One number, stated in advance. Nothing else gates deployment.

## Why AUC, and why on the test split

The product ranks applications. A reviewer works down a queue, so what matters
is whether the model puts better ventures above worse ones — not whether a
score crosses some absolute line. AUC is exactly that question: the probability
that a randomly chosen successful venture scores above a randomly chosen
unsuccessful one. Accuracy would be the wrong measure, because the classes are
unbalanced and a model that called everything unsuccessful would score well on
it while being useless in a queue.

The test split is a held-out year range the model never trains on. Training AUC
is not a gate at any threshold, because it is the number a model can always
improve by memorising.

## Why 0.65

| | test AUC |
|---|---|
| a coin flip | 0.50 |
| **the gate** | **0.65** |
| `form`, the deployed variant | 0.714 |
| `form` before the `build_label` fix | 0.695 |

0.65 sits clearly above chance and below what the model actually achieves, with
room for an ordinary run-to-run wobble but not for a real regression. The
`build_label` fix moved the model from 0.695 to 0.714; a gate above 0.695 would
have rejected the model this project shipped for most of its life, and a gate at
0.60 would have let through a model materially worse than either.

It is deliberately a floor, not a target. Its job is to catch a broken training
run — bad labels, a lost feature, a corrupted split — not to express an ambition.

## Where it is enforced

In two places, on purpose.

**At training time** — `evaluate()` in `src/ml-workflow/pipeline.py`. The last
step of the Vertex pipeline reads the metrics the training step wrote and
returns pass or fail. A model below the threshold stops there.

**At image build time** — `fetch_model.py` in `src/api-service/`. The API image
is built by pulling a named model artifact, and a model below the threshold is
refused before anything is staged into the build context.

The second exists because the first can be bypassed. Anyone can train a model
on a laptop and build an image from it, going around the pipeline entirely.
Checking at both ends means the rule holds however the model got there.

The two thresholds are separate constants — `MINIMUM_AUC` in each file —
because the API service does not import from the pipeline component.
`test_the_threshold_matches_the_pipelines` in
`src/api-service/tests/test_fetch_model.py` reads `pipeline.py` and asserts the
two still agree, so they cannot drift apart quietly.

## What is warned about but not gated

**The train/test gap.** `evaluate()` prints a warning when it exceeds 0.25:
*"it is memorising more than it is learning."* It is not a gate, because a wide
gap on a model that still ranks well is a reason to look, not a reason to block.
`form` sits at 0.079.

**Staleness.** Training reports AUC on each later year — 0.701 at +1 year
falling to 0.694 at +4. Worth knowing, not a deployment condition, because the
model is retrained rather than left to age.

## Overriding it

`--minimum-auc` on `pipeline.py`, or the `minimum_auc` input on the Retrain
workflow. There is no way to disable the check, only to change the number, and
the number used is printed in the run.

## The honest gaps

- **The pipeline does not log to W&B.** `kfp`'s `ContainerSpec` has no `env`
  parameter, so the training step runs without `WANDB_API_KEY` and its model is
  never registered as an artifact. A pipeline-trained model therefore passes the
  training-time gate but cannot be pulled by `fetch_model.py`. Closing this
  means getting the key into the step without putting it in pipeline metadata,
  which is not yet done.
- **Nothing automatically deploys a model that passes.** The gate stops a bad
  model; it does not promote a good one. Releasing the API image is still a
  deliberate act — `scripts/deploy-api.sh`.
- **The threshold has never been hit.** No model this project has trained has
  failed the gate, so the check is argued from first principles rather than
  demonstrated by a rejection.
