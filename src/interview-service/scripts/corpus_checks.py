"""Development checks for a verified corpus using real embeddings, without paid LLM calls.

These deliberately broad searches do not preselect expected source IDs. Expected
sources and passage anchors are transparent development expectations, not a
held-out benchmark, a semantic judge, or evidence that an interview is correct.
"""

from __future__ import annotations

import argparse
import json
import os
from pathlib import Path

from interviewer.corpus_release import ReleaseError, replay_release
from interviewer.retrieval import utc_now

# Editable, case-specific development expectations. Anchors are checked against
# actual passage text, never the source title, metadata, or query. Alternatives
# within a group are OR; a suitable passage must satisfy min_anchor_groups.
CHECKS = [
    {
        "name": "metric_definitions",
        "query": "A founder calls bookings and gross merchandise volume revenue. What distinctions should a reviewer establish before comparing business performance?",
        "expected_source_ids": ["FUND01"],
        "anchor_groups": [["bookings", "gross merchandise", "gmv"], ["revenue"], ["net", "gross", "recognized"]],
        "min_anchor_groups": 2,
    },
    {
        "name": "recurring_revenue_retention",
        "query": "For a subscription software business, how do customer churn and retained recurring revenue affect growth and the cost of winning new customers?",
        "expected_source_ids": ["FUND01", "FUND02"],
        "anchor_groups": [["retention", "churn", "renew"], ["customer", "revenue"], ["growth", "acquisition", "cost"]],
        "min_anchor_groups": 3,
    },
    {
        "name": "four_questions_for_product_market_fit",
        "query": "For an early product seeking product market fit, how can a team investigate its founder-specific advantage, whether customers care about the problem, whether the product changes behavior, and whether people will pay enough?",
        "expected_source_ids": ["INV01"],
        # INV01 is the companion four-question framework, not the earlier
        # hair-on-fire / hard-fact / future-vision archetype article. A passage
        # must connect a concrete question, its evidence, and the framework.
        "anchor_groups": [
            ["right to exist", "care enough", "change behavior", "pay enough"],
            ["founder-market fit", "unique advantage", "problem", "retained users", "value exchange", "asking price"],
            ["positive indicators", "terrifying question", "resolution"],
        ],
        "min_anchor_groups": 3,
    },
    {
        "name": "marketplace_geographic_expansion",
        "query": "A local marketplace works in one city. Before expanding to another city, how should a team reason about supply, demand, geographic density and rebuilding network effects?",
        "expected_source_ids": ["FUND03"],
        "anchor_groups": [["geograph", "city", "cities", "local"], ["network", "density", "liquidity"], ["expand", "expansion", "market"]],
        "min_anchor_groups": 3,
    },
    {
        "name": "segmented_user_survey_case",
        "query": "A young email product has a small group of enthusiastic users. How did a historical team use a very disappointed survey response and user segmentation to learn what to improve?",
        "expected_source_ids": ["CASE01"],
        "anchor_groups": [["very disappointed", "survey", "40%"], ["segment", "user", "customer"], ["feedback", "benefit", "product"]],
        "min_anchor_groups": 3,
    },
    {
        "name": "merchant_software_investment_case",
        "query": "What did an early investment memo identify as the opportunity and risks for software that lets small merchants create and run their own online stores?",
        "expected_source_ids": ["CASE02"],
        "anchor_groups": [["merchant", "store", "e-commerce", "ecommerce"], ["shopify", "subscription", "revenue"], ["risk", "compet", "market", "growth"]],
        "min_anchor_groups": 2,
    },
    {
        "name": "childcare_marketplace_shutdown_case",
        "query": "A childcare marketplace has demand and parents' trust but struggles to sustain the business. What can a shutdown account reveal about caregivers, costs and the limits of matching demand?",
        "expected_source_ids": ["CASE03"],
        "anchor_groups": [["childcare", "caregiver", "parent"], ["econom", "business", "cost", "sustain"], ["shut", "clos", "poppy"]],
        "min_anchor_groups": 2,
    },
    {
        "name": "classroom_to_analytics_pivot_case",
        "query": "A startup built a classroom product, saw weak usage, and later found demand for a small open source analytics library. What did the team learn from changing its product direction?",
        "expected_source_ids": ["CASE04"],
        "anchor_groups": [["analytics", "library", "open source", "open-source"], ["pivot", "classroom", "segment"], ["customer", "user", "product"]],
        "min_anchor_groups": 3,
    },
    {
        "name": "hardware_fulfillment_evidence",
        "query": "A hardware team has a working prototype and orders. What still needs to be established about manufacturing and fulfilling deliveries to customers?",
        "expected_source_ids": ["HW01", "HW02"],
        "anchor_groups": [["prototype"], ["manufactur", "production"], ["deliver", "fulfill", "ship", "backer"]],
        "min_anchor_groups": 2,
    },
    {
        "name": "program_interview_boundary",
        "query": "What happens during the ten minute accelerator interview, and which founders need to attend the conversation?",
        "filters": {"scope": "program_guidance", "profile_id": "yc_public_guidance"},
        "expected_source_ids": ["YC05"],
        "anchor_groups": [["minute"], ["founder"], ["zoom", "interview"]],
        "min_anchor_groups": 3,
    },
]


def run_checks(retrieval, *, checks: list[dict] | None = None, release_summary: dict | None = None) -> dict:
    """Inspect an already replayed service; only search is called on the service.

    Injecting the service allows collection, replay and checks to share one model
    load. Callers must replay a verified release before invoking this function.
    """
    if not retrieval.corpus_release_id or not retrieval.corpus_release_digest:
        raise ReleaseError("Corpus checks require retrieval pinned to a verified corpus release")
    if retrieval.info.get("mode") != "sentence_transformers":
        raise ReleaseError("Corpus checks require real sentence-transformer embeddings; hash wiring tests are not semantic checks")
    selected_checks = CHECKS if checks is None else checks
    if not selected_checks:
        raise ReleaseError("At least one corpus development check is required")
    results = []
    for item in selected_checks:
        filters = {"scope": "shared_knowledge", "top_k": 5, **item.get("filters", {})}
        if "allowed_source_ids" in filters:
            raise ReleaseError("Development checks cannot preselect expected sources with an allowlist")
        if filters["scope"] not in {"shared_knowledge", "program_guidance"}:
            raise ReleaseError("Corpus checks only inspect public retrieval scopes")
        filters["corpus_release_id"] = retrieval.corpus_release_id
        chunks = retrieval.search(item["query"], **filters)
        expected = set(item["expected_source_ids"])
        groups = item["anchor_groups"]
        minimum = item.get("min_anchor_groups", len(groups))
        if not expected or not groups or not 1 <= minimum <= len(groups):
            raise ReleaseError("Each check needs expected sources and valid passage anchor groups")
        matches = []
        for rank, chunk in enumerate(chunks, start=1):
            text = chunk.get("text", "").casefold()
            matched_groups = [
                {"group": index + 1, "matches": [anchor for anchor in group if anchor.casefold() in text]}
                for index, group in enumerate(groups)
            ]
            matched_groups = [group for group in matched_groups if group["matches"]]
            expected_source = chunk.get("source_id") in expected
            original_passage = chunk.get("original_or_derived") == "original" and bool(chunk.get("url"))
            matches.append({
                "rank": rank, "chunk_id": chunk.get("chunk_id"), "source_id": chunk.get("source_id"),
                "expected_source": expected_source, "original_passage": original_passage,
                "matched_anchor_groups": matched_groups,
                "suitability_check_passed": expected_source and original_passage and len(matched_groups) >= minimum,
            })
        scope_valid = all(
            chunk.get("scope") == filters["scope"]
            and not chunk.get("session_id")
            and (filters["scope"] != "program_guidance" or chunk.get("profile_id") == filters.get("profile_id"))
            for chunk in chunks
        )
        release_valid = all(
            chunk.get("corpus_release_id") == retrieval.corpus_release_id
            and chunk.get("corpus_release_digest") == retrieval.corpus_release_digest
            for chunk in chunks
        )
        suitable_ranks = [row["rank"] for row in matches if row["suitability_check_passed"]]
        checks_passed = {
            "context_present": bool(chunks),
            "scope_and_profile_isolated": scope_valid,
            "release_isolated": release_valid,
            "expected_original_passage_with_anchors": bool(suitable_ranks),
        }
        results.append({
            "name": item["name"], "query": item["query"], "filters": filters,
            "expected_source_ids": item["expected_source_ids"],
            "anchor_groups": groups, "min_anchor_groups": minimum,
            "passed": all(checks_passed.values()), "checks": checks_passed,
            "first_suitable_rank": min(suitable_ranks) if suitable_ranks else None,
            "reciprocal_rank": round(1 / min(suitable_ranks), 4) if suitable_ranks else 0,
            "passage_checks": matches, "chunks": chunks,
        })
    passed = all(row["passed"] for row in results)
    return {
        "schema_version": 1, "run_at": utc_now(),
        "status": "passed_development_checks" if passed else "needs_review", "passed": passed,
        "assessment_method": "expected_source_presence_and_case_insensitive_passage_anchor_groups",
        "runtime": retrieval.info,
        "release": release_summary or {"corpus_release_id": retrieval.corpus_release_id,
                                       "corpus_release_digest": retrieval.corpus_release_digest},
        "summary": {"checks": len(results), "passed": sum(row["passed"] for row in results),
                    "mean_reciprocal_rank": round(sum(row["reciprocal_rank"] for row in results) / len(results), 4)},
        "queries": results, "paid_llm_calls": 0,
        "limits": [
            "Queries and expected sources are development examples chosen for this corpus, not held-out evaluation.",
            "Source presence plus passage anchors is a transparent suitability heuristic, not a semantic relevance judgment or a validated quality score.",
            "All queries search their full public scope without expected-source allowlists; shared knowledge includes original sources and team cards.",
            "Scope checks reject program guidance in shared-knowledge results, other-profile guidance, private records and mixed releases.",
            "A suitable historical case or investor framework supplies context only; it cannot establish applicant facts, transferable metrics or institutional criteria.",
            "No generated interview or model response is evaluated, and no paid LLM calls are made.",
        ],
    }


def run_from_release(*, release: Path | str, database_url: str, output: Path | str,
                     data_dir: Path | str | None = None, overwrite: bool = False) -> dict:
    output = Path(output)
    if output.exists() and not overwrite:
        raise ReleaseError("Output already exists; choose another path or explicitly pass --overwrite")
    if any(path.is_symlink() for path in (output, *output.parents)):
        raise ReleaseError("Output path cannot contain symlinks")
    base = Path(data_dir) if data_dir else Path(release).absolute().parent.parent
    os.environ.setdefault("SENTENCE_TRANSFORMERS_HOME", str(base / "cache/embeddings"))
    os.environ.setdefault("HF_HOME", str(base / "cache/huggingface"))
    retrieval, summary = replay_release(release, database_url=database_url, data_dir=data_dir, demo=False)
    result = run_checks(retrieval, release_summary=summary)
    output.parent.mkdir(parents=True, exist_ok=True)
    with output.open("w" if overwrite else "x", encoding="utf-8") as handle:
        json.dump(result, handle, indent=2, ensure_ascii=False)
        handle.write("\n")
    return result


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--release", type=Path, required=True)
    parser.add_argument("--database-url", default="sqlite:///:memory:")
    parser.add_argument("--data-dir", type=Path)
    parser.add_argument("--output", type=Path, default=Path("evidence/corpus_checks.json"))
    parser.add_argument("--overwrite", action="store_true")
    args = parser.parse_args(argv)
    try:
        result = run_from_release(release=args.release, database_url=args.database_url,
                                  output=args.output, data_dir=args.data_dir, overwrite=args.overwrite)
        print(json.dumps({"status": result["status"], "summary": result["summary"],
                          "paid_llm_calls": 0}, indent=2))
        return 0 if result["passed"] else 2
    except ReleaseError as exc:
        print(f"Corpus checks failed: {exc}")
    except Exception as exc:
        # Driver errors may contain database credentials. Keep them out of logs.
        print(f"Corpus checks failed ({type(exc).__name__}); inspect local inputs and backend configuration.")
    return 2


if __name__ == "__main__":
    raise SystemExit(main())
