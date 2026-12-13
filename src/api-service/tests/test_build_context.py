"""Can this image be built from a clean clone?

A TF reported after MS4 that the application did not start with one command
after cloning, because the model had to be copied in by hand first. The cause
was that the Dockerfile COPYs `models/`, and that directory existed only on
machines where build.sh had already run -- it was not in git at all, so the
build failed on the very first thing a grader does.

That failure is invisible to everyone who already has the directory, which is
everyone who has ever worked on the repo. So it is checked here rather than
left to be noticed: this reads the Dockerfile, resolves every path it COPYs
from the build context, and asserts git tracks something at that path.

These are source-context checks. They do not execute Docker, so they do not
prove the image builds -- only that nothing it needs is missing from a clone.
"""

import shlex
import subprocess
from pathlib import Path

import pytest

HERE = Path(__file__).resolve().parent
COMPONENT = HERE.parent
REPO = COMPONENT.parents[1]


def _tracked_paths() -> set[str]:
    """Every path git tracks, relative to the repository root."""
    listing = subprocess.run(
        ["git", "ls-files", "-z"],
        cwd=REPO, capture_output=True, text=True, check=True,
    )
    return {entry for entry in listing.stdout.split("\0") if entry}


def _copied_sources() -> list[tuple[int, str]]:
    """The build-context paths the Dockerfile COPYs, with line numbers.

    Only the plain `COPY <src>... <dest>` form is understood. A COPY that
    pulls from another stage or image (`--from=`) takes nothing from the
    build context, so it is skipped. Any other flag is unrecognised, and
    this fails loudly rather than quietly checking nothing.
    """
    sources: list[tuple[int, str]] = []
    for number, line in enumerate((COMPONENT / "Dockerfile").read_text().splitlines(), 1):
        instruction = line.strip()
        if not instruction.upper().startswith("COPY "):
            continue
        tokens = shlex.split(instruction)[1:]
        if any(token.startswith("--from=") for token in tokens):
            continue
        flags = [token for token in tokens if token.startswith("--")]
        assert not flags, f"Dockerfile line {number}: unrecognised COPY flag {flags}"
        # The last token is the destination inside the image.
        for source in tokens[:-1]:
            sources.append((number, source))
    assert sources, "No COPY instructions found -- has the Dockerfile moved?"
    return sources


@pytest.mark.parametrize("number, source", _copied_sources())
def test_every_copied_path_is_in_the_clone(number, source):
    """What the Dockerfile COPYs must come out of a git clone.

    A path present on this machine but absent from git is the exact failure
    the TF hit: it builds here and nowhere else.
    """
    if "*" in source or "?" in source:
        pytest.skip(f"Wildcard source {source!r} is not resolved here")

    relative = (COMPONENT / source).resolve().relative_to(REPO).as_posix()
    tracked = _tracked_paths()

    # Either the path is a tracked file, or it is a directory git has
    # something underneath -- an empty directory cannot be tracked at all,
    # which is why models/ carries a placeholder.
    directly = relative in tracked
    underneath = any(entry.startswith(relative.rstrip("/") + "/") for entry in tracked)

    assert directly or underneath, (
        f"Dockerfile line {number} copies {source!r}, but git tracks nothing at "
        f"{relative!r}. The build works on this machine and fails on a clean "
        f"clone. If the real contents must stay out of git, track a placeholder "
        f"so the directory exists -- see src/api-service/models/.gitkeep."
    )


def test_models_directory_is_tracked_but_carries_no_weights():
    """The placeholder exists, and nothing heavy has crept in beside it.

    The point of tracking this directory is that it is empty. If a model file
    were ever committed here it would bloat the repo and, worse, a stale model
    would ship inside images built from the clone.
    """
    tracked = _tracked_paths()
    inside = {
        entry for entry in tracked
        if entry.startswith("src/api-service/models/")
    }
    assert inside, "src/api-service/models/ is not in git; a clean clone cannot build"

    weights = {
        entry for entry in inside
        if not entry.endswith("/.gitkeep")
    }
    assert not weights, (
        f"Model files are committed under src/api-service/models/: {sorted(weights)}. "
        f"Only the placeholder belongs here -- build.sh stages the real model, and "
        f"compose mounts ./data/models over it locally."
    )
