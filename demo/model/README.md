# The model that ships with the repo

`form/model.joblib` is the released ranking model, 234KB, test AUC **0.7138**.
It is the same model the deployed site serves.

## Why a model is in version control

The course requires the project to be evaluable without private systems:

> **FAQ 9 — What does "fully evaluable" mean?** We must be able to access, run,
> and evaluate all major parts of your project. Projects that rely on private
> or inaccessible components may lose credit.

Our training data is the GALI dataset, which is licensed and lives in a private
bucket. Anyone without access to that bucket cannot run `data-collector`, so
they cannot run `data-processor`, so they cannot run `model-training` — and
without a model the application will not start. A reviewer cloning this repo
would have reached a dead end on their first command.

So the model ships. The **data** does not, and never will.

## What this is not

This is not the model store. `model-training` writes to Weights & Biases, the
deployed image is built from a named release in GCS (`build.sh`), and the
promotion gate still refuses anything below 0.65 test AUC. None of that
changes. This file is a copy, kept so the application runs offline — the same
reason a repository might carry a small fixture database.

Two consequences worth knowing:

- **It goes stale.** Retraining does not update this file. The metrics above
  are what this copy scores, not what the current model scores.
- **It is never preferred.** `scripts/demo-up.sh` copies it into `data/models/`
  only when no trained model is there. A real training run always wins.

## How it gets used

```sh
./scripts/demo-up.sh
```

On a machine with no Google Cloud access and no `./data` directory, that seeds
the model from here, starts the database, the interview service, the API and
the front end, and waits until the API reports the model loaded.

To refresh this copy after a release:

```sh
cp data/models/form/model.joblib demo/model/form/
cp data/models/form/metrics.json demo/model/form/
```

Update the AUC at the top of this file when you do.
