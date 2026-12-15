"""Tests for the Vertex AI submission script.

`google-cloud-aiplatform` is not a dependency of this container -- the script
imports it lazily so that the image stays small and `train.py` runs without it.
These tests put a fake in its place, which is also the only way to assert what
we send Vertex without creating a billable job.

Two of these pin decisions that cost real time to learn: the project is pinned
to ours rather than read from GOOGLE_CLOUD_PROJECT, and an environment variable
we do not have is left out rather than passed empty, because Vertex rejects an
empty value with an error that does not name the variable.
"""

import sys
import types

import pytest


@pytest.fixture
def vertex(monkeypatch):
    """Install a fake `google.cloud.aiplatform` and record what it is asked to do."""
    seen = {"init": None, "job": None, "run": None, "waited": False}

    class FakeJob:
        resource_name = "projects/ac215-aaron/locations/us-east1/customJobs/1"

        def __init__(self, **kwargs):
            seen["job"] = kwargs

        def run(self, **kwargs):
            seen["run"] = kwargs

        def wait_for_resource_creation(self):
            seen["waited"] = True

    fake = types.ModuleType("google.cloud.aiplatform")
    fake.init = lambda **kwargs: seen.__setitem__("init", kwargs)
    fake.CustomContainerTrainingJob = FakeJob

    cloud = types.ModuleType("google.cloud")
    cloud.aiplatform = fake
    monkeypatch.setitem(sys.modules, "google.cloud", cloud)
    monkeypatch.setitem(sys.modules, "google.cloud.aiplatform", fake)
    return seen


@pytest.fixture
def mod():
    sys.path.insert(0, str(__import__("pathlib").Path(__file__).resolve().parents[1]))
    import submit_vertex
    return submit_vertex


def run_with(mod, monkeypatch, *argv):
    monkeypatch.setattr(mod.sys, "argv", ["submit_vertex.py", *argv])
    return mod.main()


def test_it_submits_the_form_variant_by_default(mod, vertex, monkeypatch):
    assert run_with(mod, monkeypatch) == 0
    assert vertex["run"]["args"] == ["--variant", "form"]


def test_the_variant_reaches_the_container_as_an_argument(mod, vertex, monkeypatch):
    run_with(mod, monkeypatch, "--variant", "baseline")
    assert vertex["run"]["args"] == ["--variant", "baseline"]
    assert vertex["job"]["display_name"] == "ranker-baseline"


def test_the_project_is_ours_and_not_whatever_the_machine_exports(mod, vertex, monkeypatch):
    monkeypatch.setenv("GOOGLE_CLOUD_PROJECT", "someone-elses-project")
    run_with(mod, monkeypatch)
    assert vertex["init"]["project"] == "ac215-aaron"


def test_it_stages_in_our_own_bucket(mod, vertex, monkeypatch):
    run_with(mod, monkeypatch)
    assert vertex["init"]["staging_bucket"].startswith("gs://")
    assert vertex["init"]["location"] == mod.REGION


def test_data_and_output_point_at_the_mounted_bucket(mod, vertex, monkeypatch):
    run_with(mod, monkeypatch)
    env = vertex["run"]["environment_variables"]
    assert env["DATA_DIR"].startswith("/gcs/")
    assert env["OUTPUT_DIR"].startswith("/gcs/")


def test_an_unset_tracking_key_is_left_out_rather_than_sent_empty(mod, vertex, monkeypatch):
    monkeypatch.delenv("WANDB_API_KEY", raising=False)
    monkeypatch.setenv("WANDB_BASE_URL", "   ")
    run_with(mod, monkeypatch)
    env = vertex["run"]["environment_variables"]
    assert "WANDB_API_KEY" not in env
    assert "WANDB_BASE_URL" not in env


def test_a_tracking_key_we_do_have_is_passed_along(mod, vertex, monkeypatch):
    monkeypatch.setenv("WANDB_API_KEY", "abc123")
    monkeypatch.setenv("WANDB_ENTITY", "accelerate")
    run_with(mod, monkeypatch)
    env = vertex["run"]["environment_variables"]
    assert env["WANDB_API_KEY"] == "abc123"
    assert env["WANDB_ENTITY"] == "accelerate"


def test_without_wait_it_does_not_block_and_waits_for_the_name(mod, vertex, monkeypatch):
    run_with(mod, monkeypatch)
    assert vertex["run"]["sync"] is False
    assert vertex["waited"] is True


def test_with_wait_it_blocks_and_skips_the_resource_poll(mod, vertex, monkeypatch):
    run_with(mod, monkeypatch, "--wait")
    assert vertex["run"]["sync"] is True
    assert vertex["waited"] is False


def test_one_replica_on_the_machine_we_chose(mod, vertex, monkeypatch):
    run_with(mod, monkeypatch)
    assert vertex["run"]["replica_count"] == 1
    assert vertex["run"]["machine_type"] == mod.MACHINE


def test_a_missing_library_says_what_to_install(mod, monkeypatch, capsys):
    monkeypatch.setitem(sys.modules, "google.cloud", types.ModuleType("google.cloud"))
    monkeypatch.delitem(sys.modules, "google.cloud.aiplatform", raising=False)
    assert run_with(mod, monkeypatch) == 1
    assert "google-cloud-aiplatform" in capsys.readouterr().err
