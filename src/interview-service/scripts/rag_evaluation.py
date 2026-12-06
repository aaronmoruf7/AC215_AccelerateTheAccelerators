"""Evaluate a frozen public corpus with cached MiniLM and predeclared source labels."""

from __future__ import annotations

import argparse
import hashlib
import importlib.metadata
import json
import os
from pathlib import Path

from interviewer import rag_evaluation
from interviewer.corpus_release import replay_release, verify_release
from interviewer.paths import asset_root
from interviewer.rag_evaluation import (
    EvaluationError,
    evaluate_retrieval,
    load_suite,
    render_markdown,
    validate_labels,
)
from interviewer.retrieval import utc_now


def _write_json(path: Path, value: dict) -> None:
    with path.open("x", encoding="utf-8") as handle:
        json.dump(value, handle, indent=2, ensure_ascii=False, allow_nan=False)
        handle.write("\n")


def run(*, release: Path, labels: Path, output_dir: Path,
        data_dir: Path | None = None, database_url: str = "sqlite:///:memory:") -> dict:
    """Freeze label bytes before replay; retain misses and never replace a run."""
    output_dir = output_dir.absolute()
    if any(path.is_symlink() for path in (output_dir, *output_dir.parents)):
        raise EvaluationError("Output directory cannot contain symlinks")
    if output_dir.exists():
        raise EvaluationError("Output directory exists; choose a new run directory")
    suite, labels_hash = load_suite(labels)
    verified = verify_release(release, data_dir=data_dir)
    validate_labels(suite, verified)
    # Model downloads are forbidden for this command, even if the caller had
    # disabled offline mode. Source replay contains no collector/network path.
    os.environ["HF_HUB_OFFLINE"] = "1"
    os.environ["TRANSFORMERS_OFFLINE"] = "1"
    os.environ["HF_HUB_DISABLE_TELEMETRY"] = "1"
    base = data_dir or release.absolute().parent.parent
    os.environ.setdefault("SENTENCE_TRANSFORMERS_HOME", str(base / "cache/embeddings"))
    os.environ.setdefault("HF_HOME", str(base / "cache/huggingface"))
    output_dir.mkdir(parents=True)
    frozen_labels = labels.read_bytes()
    if hashlib.sha256(frozen_labels).hexdigest() != labels_hash:
        raise EvaluationError("Labels changed while preparing the run")
    with (output_dir / "labels.yaml").open("xb") as handle:
        handle.write(frozen_labels)
    evaluator_hash = hashlib.sha256(Path(rag_evaluation.__file__).read_bytes()).hexdigest()
    registration = {
        "registered_at": utc_now(), "suite_id": suite.suite_id,
        "labels_sha256": labels_hash, "evaluator_sha256": evaluator_hash,
        "corpus_release_id": suite.corpus_release_id,
        "corpus_release_digest": suite.corpus_release_digest,
        "case_ids": [case.case_id for case in suite.cases],
        "k_values": suite.k_values, "offline_embeddings_required": True,
        "source_fetches": 0, "paid_llm_calls": 0,
    }
    _write_json(output_dir / "preregistration.json", registration)
    try:
        service, replay = replay_release(release, database_url=database_url,
                                         data_dir=data_dir, demo=False)
        result = evaluate_retrieval(service, suite)
        result.update(labels_sha256=labels_hash, evaluator_sha256=evaluator_hash,
                      release_inventory=replay, preregistered_at=registration["registered_at"],
                      package_versions={name: importlib.metadata.version(name)
                                        for name in ("sentence-transformers", "torch", "numpy")},
                      offline_embeddings_required=True)
        _write_json(output_dir / "results.json", result)
        with (output_dir / "report.md").open("x", encoding="utf-8") as handle:
            handle.write(render_markdown(result))
        return result
    except Exception as exc:
        # Never serialize driver errors: they may contain the database URL.
        _write_json(output_dir / "failure.json", {"failed_at": utc_now(),
                    "error_type": type(exc).__name__, "labels_sha256": labels_hash,
                    "note": "No result claimed; inspect local inputs/cache/backend. Original registration retained."})
        raise


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--release", type=Path, required=True)
    parser.add_argument("--labels", type=Path, default=asset_root() / "config/rag_evaluation.yaml")
    parser.add_argument("--output-dir", type=Path, required=True)
    parser.add_argument("--data-dir", type=Path)
    parser.add_argument("--database-url", default="sqlite:///:memory:")
    args = parser.parse_args(argv)
    try:
        result = run(release=args.release, labels=args.labels, output_dir=args.output_dir,
                     data_dir=args.data_dir, database_url=args.database_url)
        print(json.dumps({"status": result["status"], "summary": result["summary"],
                          "labels_sha256": result["labels_sha256"],
                          "paid_llm_calls": 0, "source_fetches": 0}, indent=2))
        return 0 if result["status"] == "completed_development_evaluation" else 2
    except Exception as exc:
        print(f"RAG evaluation failed ({type(exc).__name__}); inspect local inputs and retained run metadata.")
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
