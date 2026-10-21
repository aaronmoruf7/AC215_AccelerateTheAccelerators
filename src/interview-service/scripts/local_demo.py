"""Run the local MS2 demonstration against an explicitly frozen corpus release.

No source fetch or LLM call. Real embeddings by default; --demo is hash-only wiring.
"""

from __future__ import annotations

import argparse
import json
import os
from pathlib import Path
from uuid import uuid4

from contrast_demo import run as run_contrast
from corpus_checks import run_checks as run_corpus_checks
from demo_trace import run as run_interviews
from rag_demo import run_demo as run_rag

from interviewer.configuration import ROOT
from interviewer.corpus_release import replay_release
from interviewer.evolution import build_evolution
from interviewer.paths import data_root
from interviewer.storage import create_store


def run(*, release, output, data_dir=None, demo=False):
    release = Path(release).expanduser().absolute()
    data_dir = data_root(data_dir) if data_dir or os.getenv("INTERVIEWER_DATA_DIR") else release.parent.parent
    output = Path(output)
    if output.exists():
        raise ValueError("Evidence output already exists; choose a new --output directory")
    url = f"sqlite:///{data_dir}/runtime/local-stage-{uuid4().hex[:8]}.sqlite"
    retrieval, release_summary = replay_release(
        release, database_url=url, data_dir=data_dir, demo=demo,
    )
    # Complete retrieval checks before writing a success-looking evidence folder.
    rag = run_rag(retrieval, release_summary=release_summary)
    corpus_checks = None if demo else run_corpus_checks(retrieval, release_summary=release_summary)
    output.mkdir(parents=True)
    (output / "rag.json").write_text(json.dumps(rag, indent=2, ensure_ascii=False) + "\n")
    if corpus_checks is not None:
        (output / "corpus-checks.json").write_text(json.dumps(corpus_checks, indent=2, ensure_ascii=False) + "\n")
    run_interviews(output / "interviews", retrieval=retrieval, database_url=url)
    interviews = json.loads((output / "interviews/run_summary.json").read_text())
    contrast = run_contrast(output / "contrast.json", retrieval=retrieval,
                           database_url=url, data_dir=data_dir)
    evolution_dir = output / "evolution"
    evolution_dir.mkdir()
    store = create_store(url)
    for branch in contrast["branches"]:
        current = store.get(branch["session_id"])
        history = store.history(branch["session_id"])
        for phase in ("before", "after"):
            view = build_evolution(history, current, revision=branch[f"{phase}_revision"])
            (evolution_dir / f"{branch['id']}-{phase}.json").write_text(
                json.dumps(view, indent=2, ensure_ascii=False) + "\n"
            )
    summary = {
        "schema_version": 1,
        "fixture": "Synthetic development demonstrations; not held-out model evaluation",
        "passed": rag["passed"] and interviews["all_passed"] and contrast["passed"] and (corpus_checks is None or corpus_checks["passed"]),
        "reasoning": "scripted_demo",
        "live_llm_calls": 0,
        "source_fetches": 0,
        "retrieval": retrieval.info,
        "release": release_summary,
        "checks": {"rag": rag["passed"], "interviews": interviews["all_passed"],
                   "contrast": contrast["passed"],
                   "corpus": corpus_checks["passed"] if corpus_checks is not None else "skipped_hash_wiring_only"},
        "artifacts": {"rag": "rag.json", "interviews": "interviews/run_summary.json",
                      "contrast": "contrast.json", "evolution": "evolution/",
                      "corpus": "corpus-checks.json" if corpus_checks is not None else None},
        "limits": [
            "Interview judgments are scripted fixtures; Gemini semantic quality is unverified.",
            "SQLite retrieval is verified here; PostgreSQL/pgvector and Docker need the team's execution.",
            "Browser interactions are checked separately by scripts/browser_smoke.cjs.",
            "Broad corpus checks use top-five source/passage heuristics, not held-out relevance judgments or the interview's smaller retrieval window.",
        ],
    }
    (output / "summary.json").write_text(json.dumps(summary, indent=2) + "\n")
    return summary


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--release", type=Path, default=ROOT / "data/releases/ms2-local-v2.json")
    parser.add_argument("--output", type=Path, default=ROOT / "evidence/local-stage-v2")
    parser.add_argument("--data-dir", type=Path)
    parser.add_argument("--demo", action="store_true", help="Explicit hash-vector wiring check")
    args = parser.parse_args(argv)
    try:
        summary = run(release=args.release, output=args.output, data_dir=args.data_dir, demo=args.demo)
    except Exception as exc:
        print(f"Local demonstration failed ({type(exc).__name__}); check release files and output path.")
        return 1
    print(json.dumps({"passed": summary["passed"], "output": str(args.output),
                      "retrieval": summary["retrieval"], "checks": summary["checks"]}, indent=2))
    return 0 if summary["passed"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
