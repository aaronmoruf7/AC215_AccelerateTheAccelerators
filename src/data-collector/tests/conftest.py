"""Fixtures for the data-collector tests.

Nothing here touches the bucket. The GALI release is licensed data behind a
private bucket, so a test that downloaded it could not run in CI and would need
credentials nobody should have to hold to run the suite. The Google client is
replaced with a fake that records what was asked of it.
"""

import base64
import hashlib
import sys
import types
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import collect


def md5_of(data: bytes) -> str:
    """The bucket reports md5 base64-encoded, so a fake blob must too."""
    return base64.b64encode(hashlib.md5(data).digest()).decode()


@pytest.fixture
def bucket(monkeypatch, tmp_path):
    """Put a fake GCS client in place and point the output at a temp folder.

    Call it with the blob's size and md5, or with an exception for `reload` to
    raise. It returns a record of what the script did.
    """
    monkeypatch.setattr(collect, "OUTPUT_DIR", tmp_path)

    def install(*, size=10, md5="", raises=None, contents=b"xlsx-bytes"):
        record = {"downloaded_to": None, "reloaded": False}

        class FakeBlob:
            def __init__(self):
                self.size = size
                self.md5_hash = md5

            def reload(self):
                record["reloaded"] = True
                if raises is not None:
                    raise raises

            def download_to_filename(self, dest, checksum=None):
                record["downloaded_to"] = Path(dest)
                Path(dest).write_bytes(contents)

        class FakeBucket:
            def blob(self, name):
                record["object"] = name
                return FakeBlob()

        class FakeClient:
            def bucket(self, name):
                record["bucket"] = name
                return FakeBucket()

        monkeypatch.setattr(collect.storage, "Client", lambda: FakeClient())
        record["dir"] = tmp_path
        return record

    return install


@pytest.fixture
def mod():
    return collect


@pytest.fixture
def no_credentials_error():
    return collect.DefaultCredentialsError("no ADC on this machine")


@pytest.fixture
def forbidden_error():
    return collect.Forbidden("no objectViewer")


@pytest.fixture
def not_found_error():
    return collect.NotFound("no such object")


@pytest.fixture
def fake_module():
    """A throwaway module object, for tests that need to stand one in."""
    return types.ModuleType
