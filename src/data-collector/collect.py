"""Fetch the raw GALI spreadsheet from the bucket into the shared data folder.

The file is licensed research data, so it never goes in git. It lives in the
bucket; this container copies it next to the pipeline so data-processor can
read it. The exact version used is pinned by gali.dvc at the repo root.

Credentials come from the machine (Application Default Credentials), never from
a key file in the repo.
"""

import base64
import hashlib
import os
import sys
from pathlib import Path

from google.api_core.exceptions import Forbidden, NotFound
from google.auth.exceptions import DefaultCredentialsError
from google.cloud import storage

# ---------------------------------------------------------------- configuration

GCS_BUCKET = os.environ.get("GCS_BUCKET", "ac215-accelerator-data")
GCS_OBJECT = os.environ.get("GCS_OBJECT", "raw/gali/GALI_External_DataRelease_2020.xlsx")
OUTPUT_DIR = Path(os.environ.get("OUTPUT_DIR", "/data/raw"))


def main() -> int:
    # docker-compose mounts the laptop's ADC file. On the VM that file does not
    # exist, so Docker mounts an empty directory instead; drop the variable so
    # the client falls back to the VM's metadata-server credentials.
    creds = os.environ.get("GOOGLE_APPLICATION_CREDENTIALS")
    if creds and not Path(creds).is_file():
        del os.environ["GOOGLE_APPLICATION_CREDENTIALS"]

    # This is the first container `docker compose up` runs, so it is also the first
    # thing anyone outside the team meets. Without credentials the Google library
    # raises DefaultCredentialsError, and without bucket access it raises Forbidden
    # -- both as tracebacks that say nothing about what to do. Someone reading one
    # of those cannot tell a missing login from a missing grant from a broken repo,
    # so say which it is and what fixes it. The exit code is unchanged: compose
    # still stops here, because nothing downstream can run without the data.
    try:
        blob = storage.Client().bucket(GCS_BUCKET).blob(GCS_OBJECT)
        blob.reload()
    except DefaultCredentialsError:
        print(
            f"error: no Google credentials on this machine, so gs://{GCS_BUCKET} cannot be read.\n"
            "       On a laptop:  gcloud auth application-default login\n"
            "                     cp docker-compose.override.yml.example docker-compose.override.yml\n"
            "       On a GCE VM:  credentials come from the metadata server; check the VM's\n"
            "                     service account has objectViewer on the bucket.\n"
            "       Note that `gcloud auth login` is NOT enough -- it does not write the file\n"
            "       containers read. See docs/pipeline.md.",
            file=sys.stderr,
        )
        return 1
    except Forbidden:
        print(
            f"error: these credentials cannot read gs://{GCS_BUCKET}/{GCS_OBJECT}.\n"
            "       The GALI release is licensed data in a private bucket, so access is granted\n"
            "       per account. Ask the team for objectViewer on the bucket, or train from a\n"
            "       local copy: see 'Reproducing this without access to our project' in README.md.",
            file=sys.stderr,
        )
        return 1
    except NotFound:
        print(
            f"error: gs://{GCS_BUCKET}/{GCS_OBJECT} does not exist.\n"
            "       Override GCS_BUCKET or GCS_OBJECT if the release moved.",
            file=sys.stderr,
        )
        return 1

    dest = OUTPUT_DIR / Path(GCS_OBJECT).name

    # Skip the download when an identical copy is already there. The bucket's
    # md5 is base64, and comparing size+md5 is what gsutil itself does.
    if dest.exists() and dest.stat().st_size == blob.size:
        local_md5 = base64.b64encode(hashlib.md5(dest.read_bytes()).digest()).decode()
        if local_md5 == blob.md5_hash:
            print(f"up to date: {dest}")
            return 0

    OUTPUT_DIR.mkdir(parents=True, exist_ok=True)
    print(f"downloading gs://{GCS_BUCKET}/{GCS_OBJECT} ({blob.size / 1e6:.1f} MB)")
    blob.download_to_filename(dest, checksum="md5")
    print(f"wrote {dest}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
