"""Save a scripted contrasting-answer demonstration; never invoke a paid LLM."""

from __future__ import annotations

import argparse
import json
import os
from pathlib import Path

from interviewer.bootstrap import build_controller
from interviewer.configuration import Configuration
from interviewer.contrast_demo import ContrastDemoError, run_contrast_demo
from interviewer.controller import InterviewController
from interviewer.paths import data_root, database_location
from interviewer.providers import create_provider
from interviewer.storage import create_store


def run(output: Path | str, *, retrieval=None, database_url=None, release=None,
        data_dir=None, root=None, demo=False, overwrite=False) -> dict:
    """Optionally reuse an already prepared retrieval service and its model load."""
    output = Path(output)
    if output.exists() and not overwrite:
        raise ContrastDemoError("Output already exists; choose another path or explicitly pass --overwrite")
    if any(path.is_symlink() for path in (output, *output.parents)):
        raise ContrastDemoError("Output path cannot contain symlinks")
    if retrieval is not None and release is not None:
        raise ContrastDemoError("Supply prepared retrieval or a release, not both")
    selected_release = release or os.getenv("CORPUS_RELEASE_MANIFEST")
    if data_dir is None and not os.getenv("INTERVIEWER_DATA_DIR") and selected_release:
        data_dir = Path(selected_release).absolute().parent.parent
    if retrieval is None:
        controller = build_controller(
            root=root, data_dir=data_dir, database_url=database_url, mode="demo",
            embedding_backend="hash" if demo or not selected_release else "sentence_transformers",
            corpus_release=selected_release,
        )
    else:
        config = Configuration(root)
        url = database_location(database_url, data_dir=data_root(data_dir, root=config.root))
        controller = InterviewController(create_store(url), retrieval, config, create_provider, "demo")
    result = run_contrast_demo(controller)
    output.parent.mkdir(parents=True, exist_ok=True)
    with output.open("w" if overwrite else "x", encoding="utf-8") as handle:
        json.dump(result, handle, indent=2, ensure_ascii=False)
        handle.write("\n")
    return result


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--release", type=Path, help="Replay a frozen release using real MiniLM by default")
    parser.add_argument("--database-url", help="Persistent session database; defaults to the configured local database")
    parser.add_argument("--data-dir", type=Path)
    parser.add_argument("--root", type=Path)
    parser.add_argument("--output", type=Path, default=Path("evidence/contrast_demo.json"))
    parser.add_argument("--demo", action="store_true", help="Explicitly use hash embeddings when replaying a release")
    parser.add_argument("--overwrite", action="store_true")
    args = parser.parse_args(argv)
    try:
        result = run(args.output, database_url=args.database_url, release=args.release,
                     data_dir=args.data_dir, root=args.root, demo=args.demo, overwrite=args.overwrite)
        print(json.dumps({"demo_id": result["demo_id"], "passed": result["passed"],
                          "checks": result["checks"], "paid_llm_calls": 0}, indent=2))
        return 0 if result["passed"] else 2
    except ContrastDemoError as exc:
        print(f"Contrasting-answer demo failed: {exc}")
    except Exception as exc:
        # A database driver exception may contain credentials; never print it.
        print(f"Contrasting-answer demo failed ({type(exc).__name__}); inspect local configuration.")
    return 2


if __name__ == "__main__":
    raise SystemExit(main())
