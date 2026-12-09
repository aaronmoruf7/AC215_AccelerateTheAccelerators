"""Every module the service imports has to be in the image.

The Dockerfile names its sources one by one rather than copying the directory,
which keeps tests and stray files out of the image. The cost is that adding a
module and forgetting this line produces an image that builds cleanly, passes
every test, and then dies on start-up:

    ModuleNotFoundError: No module named 'reviewer_auth'

That happened on 8 December and cost a deploy. This test reads the Dockerfile
and the imports and compares them, so the next time it fails here instead.
"""

import ast
import pathlib

HERE = pathlib.Path(__file__).resolve().parents[1]


def _copied_modules() -> set[str]:
    copied: set[str] = set()
    for line in (HERE / "Dockerfile").read_text().splitlines():
        line = line.strip()
        if not line.upper().startswith("COPY ") or "--from=" in line:
            continue
        for token in line.split()[1:-1]:
            if token.endswith(".py"):
                copied.add(token[:-3])
    return copied


def _local_modules() -> set[str]:
    return {p.stem for p in HERE.glob("*.py") if p.stem != "fetch_model"}


def test_every_local_import_is_copied_into_the_image():
    copied = _copied_modules()
    missing = []
    for path in HERE.glob("*.py"):
        if path.stem not in copied:
            continue  # not shipped; its own imports are checked where it is
        tree = ast.parse(path.read_text())
        for node in ast.walk(tree):
            names = []
            if isinstance(node, ast.Import):
                names = [a.name.split(".")[0] for a in node.names]
            elif isinstance(node, ast.ImportFrom) and node.level == 0 and node.module:
                names = [node.module.split(".")[0]]
            for name in names:
                if name in _local_modules() and name not in copied:
                    missing.append(f"{path.name} imports {name}, which the Dockerfile does not COPY")
    assert not missing, "\n".join(missing)


def test_fetch_model_is_deliberately_not_in_the_image():
    """It runs at build time to stage the model; shipping it would be noise."""
    assert "fetch_model" not in _copied_modules()
