"""Tests for staging a model into the image from the W&B artifact store.

Nothing here reaches the network. `wandb` is replaced with a stub, because the
behaviour worth testing is the gate -- what gets refused -- and a test that
needs a real artifact store is a test nobody runs.
"""

import json
import re
import sys
from pathlib import Path

import pytest

HERE = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(HERE))

import fetch_model  # noqa: E402


class _Artifact:
    """Stands in for a wandb Artifact."""

    def __init__(self, metadata, files=("model.joblib", "metrics.json"), tmp=None):
        self.metadata = metadata
        self.name = "model-form:v7"
        self.version = "v7"
        self.digest = "deadbeef"
        self._files = files
        self._tmp = tmp

    def download(self):
        d = self._tmp / "downloaded"
        d.mkdir(parents=True, exist_ok=True)
        for f in self._files:
            (d / f).write_text("{}" if f.endswith(".json") else "not-a-real-model")
        return str(d)


@pytest.fixture
def wandb_stub(monkeypatch, tmp_path):
    """Install a fake `wandb` module and return a setter for the artifact."""
    import types

    holder = {}

    class _Api:
        def artifact(self, ref, type=None):
            holder["ref"] = ref
            art = holder["artifact"]
            if isinstance(art, Exception):
                raise art
            return art

    mod = types.ModuleType("wandb")
    mod.Api = _Api
    # fetch_model asks the library whether it is authenticated, so the stub has
    # to answer that too.
    mod.api = types.SimpleNamespace(api_key="not-a-real-key")
    monkeypatch.setitem(sys.modules, "wandb", mod)
    monkeypatch.setenv("WANDB_API_KEY", "not-a-real-key")

    def give(metadata, files=("model.joblib", "metrics.json")):
        holder["artifact"] = _Artifact(metadata, files, tmp_path)
        return holder

    give.holder = holder
    give.fail_with = lambda exc: holder.__setitem__("artifact", exc)
    return give


def _run(dest, *extra):
    argv = ["fetch_model.py", "--variant", "form", "--dest", str(dest), *extra]
    import unittest.mock

    with unittest.mock.patch.object(sys, "argv", argv):
        return fetch_model.main()


def test_the_threshold_matches_the_pipelines(_=None):
    """The two gates must agree.

    `evaluate()` in the ml-workflow pipeline gates training; this module gates
    the image. They are separate constants on purpose -- the API service does
    not import from the pipeline component -- so this is what keeps them from
    drifting apart. Read as text rather than imported, because importing the
    pipeline needs kfp.
    """
    src = (HERE / ".." / "ml-workflow" / "pipeline.py").resolve().read_text()
    found = re.search(r"^MINIMUM_AUC\s*=\s*([0-9.]+)", src, re.MULTILINE)
    assert found, "could not find MINIMUM_AUC in pipeline.py"
    assert float(found.group(1)) == fetch_model.MINIMUM_AUC


def test_a_model_below_the_threshold_is_refused(wandb_stub, tmp_path, capsys):
    wandb_stub({"test_auc": 0.61, "gap": 0.1})
    assert _run(tmp_path / "models") == 1
    assert "below the" in capsys.readouterr().err
    # Nothing staged. A refused model must not leave a half-built directory
    # that a later `docker build` would happily copy in.
    assert not (tmp_path / "models" / "form" / "model.joblib").exists()


def test_a_model_at_the_threshold_is_accepted(wandb_stub, tmp_path):
    wandb_stub({"test_auc": fetch_model.MINIMUM_AUC, "gap": 0.1})
    assert _run(tmp_path / "models") == 0
    assert (tmp_path / "models" / "form" / "model.joblib").exists()


def test_metadata_without_test_auc_is_refused(wandb_stub, tmp_path, capsys):
    """An artifact with no metrics is not a pass by default."""
    wandb_stub({"gap": 0.1})
    assert _run(tmp_path / "models") == 1
    assert "no test_auc" in capsys.readouterr().err


def test_it_records_which_version_went_in(wandb_stub, tmp_path):
    """The point of the whole exercise: the image can name its model."""
    wandb_stub({"test_auc": 0.714, "gap": 0.09})
    assert _run(tmp_path / "models") == 0
    recorded = json.loads((tmp_path / "models" / "form" / "model_source.json").read_text())
    assert recorded["version"] == "v7"
    assert recorded["digest"] == "deadbeef"
    assert recorded["test_auc"] == 0.714


def test_a_missing_file_in_the_artifact_is_refused(wandb_stub, tmp_path, capsys):
    wandb_stub({"test_auc": 0.714}, files=("metrics.json",))
    assert _run(tmp_path / "models") == 1
    assert "does not contain model.joblib" in capsys.readouterr().err


def test_no_credentials_fails_without_falling_back(wandb_stub, tmp_path, capsys, monkeypatch):
    """It must not quietly use local disk instead -- that is the bug this
    whole change exists to remove."""
    import types

    wandb_stub({"test_auc": 0.714})
    sys.modules["wandb"].api = types.SimpleNamespace(api_key=None)
    monkeypatch.delenv("WANDB_API_KEY", raising=False)
    assert _run(tmp_path / "models") == 2
    assert "no W&B credentials found" in capsys.readouterr().err


def test_credentials_come_from_the_library_not_from_os_environ(wandb_stub, tmp_path, monkeypatch):
    """The regression this guards against.

    The first version of _has_credentials checked WANDB_API_KEY and then parsed
    ~/.netrc by hand, and told a genuinely logged-in machine it had no
    credentials. wandb resolves its key from the environment, its own config
    and netrc; asking it is the only reliable question. So: no environment
    variable, library says authenticated, build proceeds.
    """
    wandb_stub({"test_auc": 0.714})
    monkeypatch.delenv("WANDB_API_KEY", raising=False)
    assert _run(tmp_path / "models") == 0
    assert (tmp_path / "models" / "form" / "model.joblib").exists()


def test_a_library_that_raises_is_treated_as_unauthenticated(wandb_stub, tmp_path):
    class _Boom:
        @property
        def api_key(self):
            raise RuntimeError("no config")

    wandb_stub({"test_auc": 0.714})
    sys.modules["wandb"].api = _Boom()
    assert _run(tmp_path / "models") == 2


def test_the_version_is_passed_through(wandb_stub, tmp_path):
    holder = wandb_stub({"test_auc": 0.714})
    assert _run(tmp_path / "models", "--version", "v3") == 0
    # The ref is what W&B is actually asked for, so this is the difference
    # between pinning a version and silently taking whatever is newest.
    assert holder["ref"].endswith("model-form:v3")
