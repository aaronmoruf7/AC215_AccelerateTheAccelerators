# data-collector

Fetches the raw GALI spreadsheet from the bucket into the shared `data/` folder, where
`data-processor` picks it up.

```
gs://ac215-accelerator-data/raw/gali/GALI_External_DataRelease_2020.xlsx  →  data/raw/
```

The file is licensed research data. It never goes in git, only the small `gali.dvc` pointer at the
repo root does.

## Run it

Once, on your laptop (the VM needs nothing):

```bash
gcloud auth application-default login     # Harvard email
gcloud auth application-default set-quota-project ac215-aaron
```

Then from the repo root:

```bash
docker compose up --build data-collector
# -> data/raw/GALI_External_DataRelease_2020.xlsx
```

It skips the download if an identical copy (same size and md5) is already there.

| variable | default |
|---|---|
| `GCS_BUCKET` | `ac215-accelerator-data` |
| `GCS_OBJECT` | `raw/gali/GALI_External_DataRelease_2020.xlsx` |
| `OUTPUT_DIR` | `/data/raw` |

Credentials come from the machine, and `docker-compose.yml` names none. With nothing set, the
Google client library asks the machine: on the VM that is the metadata server, which returns a
short-lived token for the VM's service account.

A laptop has no metadata server. Copy `docker-compose.override.yml.example` to
`docker-compose.override.yml` (untracked) and run `gcloud auth application-default login`; the
override mounts the resulting file read-only. Never put a key file in the repo.

## Data versioning (DVC)

DVC is initialised at the repo root with the bucket as its remote (`gs://ac215-accelerator-data/dvc-store`).
`gali.dvc` records the md5 of the exact file we train on, so a commit hash tells you which data
version trained which model.

On a fresh clone, without Docker:

```bash
uv tool install "dvc[gs]"
dvc pull                                  # -> data/raw/GALI_External_DataRelease_2020.xlsx
```

If the raw data ever changes, put the new file at `data/raw/`, then run
`dvc add data/raw/GALI_External_DataRelease_2020.xlsx`, copy the new `md5` and `size` from the pointer it writes into `gali.dvc` and delete that pointer,
then `dvc push gali.dvc`, and commit `gali.dvc`.

**Why the pointer is at the repo root.** `data/` is git-ignored. DVC skips git-ignored folders when
it looks for pointer files, so a pointer inside `data/raw/` would be invisible to a plain `dvc pull`.
