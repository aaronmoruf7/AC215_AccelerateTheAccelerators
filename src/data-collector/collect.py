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

    blob = storage.Client().bucket(GCS_BUCKET).blob(GCS_OBJECT)
    blob.reload()  # fails loudly here if the object or our access is missing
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
