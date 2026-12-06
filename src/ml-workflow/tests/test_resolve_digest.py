"""An unpinned pipeline run is not a reproducible one.

The Milestone 3 feedback asked us to make sure every pipeline run uses the exact
version of the code we expect. `resolve_digest` is what enforces that, so these
tests are about the ways it could quietly fail to.
"""
from subprocess import CompletedProcess

import pytest

import pipeline

REPO = "us-east1-docker.pkg.dev/ac215-aaron/accelerator/data-processor"
SHA = "sha256:" + "ab" * 32


def gcloud_returns(monkeypatch, stdout="", stderr="", code=0):
    calls = []

    def fake_run(argv, **kwargs):
        calls.append(argv)
        return CompletedProcess(argv, code, stdout=stdout, stderr=stderr)

    monkeypatch.setattr(pipeline.subprocess, "run", fake_run)
    return calls


def test_a_reference_that_is_already_a_digest_is_left_alone(monkeypatch):
    calls = gcloud_returns(monkeypatch)
    assert pipeline.resolve_digest(f"{REPO}@{SHA}") == f"{REPO}@{SHA}"
    assert calls == [], "an already-pinned image must not need the network"


def test_a_tag_is_replaced_by_the_digest_it_points_at(monkeypatch):
    calls = gcloud_returns(monkeypatch, stdout=SHA + "\n")
    assert pipeline.resolve_digest(f"{REPO}:latest") == f"{REPO}@{SHA}"
    assert f"{REPO}:latest" in calls[0], "it must ask about the reference it was given"


def test_an_image_that_was_never_pushed_stops_the_run(monkeypatch):
    # The failure that matters: submitting against an image that is not there.
    # Better to refuse than to submit something unpinned.
    gcloud_returns(monkeypatch, stderr="NOT_FOUND: name unknown", code=1)
    with pytest.raises(RuntimeError, match="Could not resolve"):
        pipeline.resolve_digest(f"{REPO}:latest")


def test_a_successful_lookup_that_returns_nothing_is_still_a_failure(monkeypatch):
    # gcloud can exit 0 and print an empty line. Taking that at face value
    # would build `repo@` and submit it.
    gcloud_returns(monkeypatch, stdout="\n", code=0)
    with pytest.raises(RuntimeError, match="Could not resolve"):
        pipeline.resolve_digest(f"{REPO}:latest")


def test_a_lookup_that_returns_something_other_than_a_digest_is_rejected(monkeypatch):
    gcloud_returns(monkeypatch, stdout="Updated property [core/project].\n", code=0)
    with pytest.raises(RuntimeError, match="Could not resolve"):
        pipeline.resolve_digest(f"{REPO}:latest")


@pytest.mark.parametrize("reference", ["data-processor", "", "data-processor:latest"])
def test_a_reference_without_a_repository_is_refused_before_asking_anyone(monkeypatch, reference):
    calls = gcloud_returns(monkeypatch)
    with pytest.raises(ValueError):
        pipeline.resolve_digest(reference)
    assert calls == []


def test_the_error_tells_you_how_to_pin_it_yourself(monkeypatch):
    gcloud_returns(monkeypatch, stderr="PERMISSION_DENIED", code=1)
    with pytest.raises(RuntimeError) as raised:
        pipeline.resolve_digest(f"{REPO}:latest")
    message = str(raised.value)
    assert "PROCESS_IMAGE=" in message and "@sha256:" in message
    assert "--allow-floating-tags" in message


def test_floating_tags_are_allowed_only_on_demand_and_say_so(monkeypatch, tmp_path, capsys):
    # The escape hatch exists for inspecting the compiled YAML offline. It must
    # announce itself, because a run compiled this way is not reproducible.
    called = []
    monkeypatch.setattr(pipeline, "resolve_digest", lambda ref: called.append(ref))
    monkeypatch.setattr("sys.argv", ["pipeline.py", "--allow-floating-tags",
                                     "--out", str(tmp_path / "p.yaml")])
    assert pipeline.main() == 0
    assert called == [], "nothing should have been resolved"
    assert "not pinned" in capsys.readouterr().out


def test_an_unresolvable_image_stops_before_anything_is_compiled(monkeypatch, tmp_path, capsys):
    def refuse(reference):
        raise RuntimeError("Could not resolve " + reference)

    out = tmp_path / "p.yaml"
    monkeypatch.setattr(pipeline, "resolve_digest", refuse)
    monkeypatch.setattr("sys.argv", ["pipeline.py", "--out", str(out)])
    assert pipeline.main() == 1
    assert not out.exists(), "a pipeline must not be written from images we could not pin"
    assert "Could not resolve" in capsys.readouterr().err


def test_compiling_without_submitting_pins_the_images_and_runs_nothing(monkeypatch, tmp_path, capsys):
    out = tmp_path / "p.yaml"
    monkeypatch.setattr(pipeline, "resolve_digest", lambda ref: f"{REPO}@{SHA}")
    monkeypatch.setattr("sys.argv", ["pipeline.py", "--out", str(out)])
    assert pipeline.main() == 0
    assert out.exists()
    printed = capsys.readouterr().out
    assert "Nothing has run" in printed
    assert SHA in out.read_text(), "the compiled pipeline must name the digest, not the tag"
