# MS3 labelled retrieval development evidence

Recorded 2026-11-10T01:43:18.062081+00:00. Status: **completed_development_evaluation**. No paid model calls or source fetches were made.

## Reproduce and audit

This run was made on **9 November 2026, 20:43 EST** (the machine-readable timestamp
below is UTC). It addresses MS3's request for a visible query/context example and
labelled retrieval checks. It evaluates retrieval only; it makes no claim about
Gemini reasoning, interview selection, applicant quality or cloud deployment.

The frozen corpus contains **20 original public sources, 6 separately labelled
authored cards and 199 chunks**. Its bytes and chunk settings were verified before
indexing into a new in-memory SQLite database. Cached MiniLM weights supplied
real semantic embeddings. No database containing interview sessions was used.

The ten cases were inherited unchanged from the earlier corpus development
checks. The new YAML makes each relevant-source label and its rationale explicit.
They are project-authored labels, **not an independent human relevance benchmark**.
The evaluator freezes the YAML and its digest before retrieval; no query, label or
anchor was changed in response to this run. Other sources are unjudged rather
than declared irrelevant. All applicable originals and cards competed in search.

From the component root, with the embedding dependencies already installed:

```sh
make rag-evaluate \
  RELEASE=data/releases/ms2-local-v2.json \
  LABELS=config/rag_evaluation.yaml \
  RAG_EVAL_OUT=evidence/ms3-rag-20261109/run-02
```

The Make target uses the frozen lockfile and embedding extra, with both dependency
and model downloads disabled. Its default output is
`evidence/ms3-rag-evaluation`; a second run must use a new `RAG_EVAL_OUT`.
An equivalent direct command that uses the already installed environment is:

```sh
PYTHONPATH=src HF_HUB_OFFLINE=1 TRANSFORMERS_OFFLINE=1 \
  uv run --no-sync python scripts/rag_evaluation.py \
  --release data/releases/ms2-local-v2.json \
  --labels config/rag_evaluation.yaml \
  --output-dir evidence/ms3-rag-20261109/run-02
```

Choose a **new** output directory for each run. The command refuses existing
outputs, enforces offline model loading, and never fetches source pages or falls
back to hash vectors. A cache miss fails visibly. A fresh source checkout also
needs the separately provisioned frozen manifest and matching snapshot tree;
tracked inventory/cards alone cannot reconstruct these historical bytes. See
[corpus provenance](corpus.md) and [snapshot setup](local-demo.md).

The reusable Python entry point is
`interviewer.rag_evaluation.evaluate_retrieval(retrieval, suite)`; it only calls
`search` on an already verified, pinned service. `validate_labels` checks source
IDs and scopes against the verified release before loading the model. Scope,
profile, release and exact passage hashes are checked before any returned text
is saved. No private session is included.

Local full results, exact passage texts, frozen labels and preregistration are
under `evidence/ms3-rag-20261109/run-01/`; they are ignored and deliberately absent
from Git/source handoffs. This Markdown is the small reviewable evidence artifact.
The query trace below lists every returned chunk; source excerpts are intentionally
short rather than a redistribution of the collected documents.

## Exact inputs

- Suite: ms3-public-retrieval-dev-v1; labels SHA-256: fa2fc9fddf5773d3e3b2e00d141fa1164a7074c857e0b9ee23765597ee904e66.
- Release: ms2-local-v2; digest: 7902fd94e78fde13c9be87fcebae292600300d53127d27f1fef3b0cadd203c74.
- Embeddings: sentence-transformers/all-MiniLM-L6-v2@c9745ed1d9f207416be6d2e6f8de32d1f16199bf; dimension 384; backend sqlite.
- Evaluator SHA-256: f2c5c50be804eec7211199f3bc7e7ae6a493f30f4f824842273340442bc382e2.
- Label definitions and query text: [config/rag_evaluation.yaml](../config/rag_evaluation.yaml).

## Source-level rank metrics

Hit@k is the fraction of queries with an original passage from a labelled relevant source in the first k results. MRR@k averages 1/rank of the first such passage, or zero on a miss. Other sources are unjudged. These are not passage-accuracy, answer-quality or applicant-quality scores.

| k | Source Hit@k | Source MRR@k |
|---:|---:|---:|
| 1 | 0.900 | 0.900 |
| 3 | 0.900 | 0.900 |
| 5 | 1.000 | 0.925 |

Separate inherited passage-anchor diagnostic: 10/10 queries have a matching original passage.

| Case | Labelled sources | First labelled original rank | Ranked sources returned |
|---|---|---:|---|
| metric_definitions | FUND01 | 1 | FUND01, FUND01, FUND01, FUND01, FUND01 |
| recurring_revenue_retention | FUND01, FUND02 | 1 | FUND01, FUND01, FUND01, CASE02, FUND02 |
| four_questions_for_product_market_fit | INV01 | 4 | YC04, CASE01, CASE04, INV01, YC04 |
| marketplace_geographic_expansion | FUND03 | 1 | FUND03, FUND03, FUND03, FUND03, FUND03 |
| segmented_user_survey_case | CASE01 | 1 | CASE01, CASE01, CASE01, CASE01, CASE01 |
| merchant_software_investment_case | CASE02 | 1 | CASE02, FUND03, CASE02, CASE02, FUND03 |
| childcare_marketplace_shutdown_case | CASE03 | 1 | CASE03, FUND03, FUND03, FUND03, CASE03 |
| classroom_to_analytics_pivot_case | CASE04 | 1 | CASE04, CASE04, CASE04, CASE04, CASE04 |
| hardware_fulfillment_evidence | HW01, HW02 | 1 | HW01, CARD_HARDWARE, INV01, FUND03, HW01 |
| program_interview_boundary | YC05 | 1 | YC05, YC05, YC01, YC05, YC05 |

## Review of this result

The labelled source appeared at rank 1 for 9/10 cases. The PMF-framework case
missed at k=1 and k=3: YC advice and two founder cases ranked above the labelled
Sequoia framework, which appeared at rank 4 (similarity 0.576483). Those other
sources are not automatically wrong, but the predeclared source expectation was
not met within the first three results. The labels and query were retained.

A source hit still overstates passage usefulness if interpreted too broadly.
For the metrics-definitions query, rank 1 is an a16z passage about gross profit;
the more directly requested bookings/revenue and GMV/revenue distinctions occur
at ranks 3 and 4. The PMF passage at rank 4 covers founder advantage, not all four
parts of the multi-part question. These manual observations explain why **100%
source Hit@5 is not 100% correct context**, and why the 10/10 anchor diagnostic is
only a lexical check.

The hardware result at rank 1 does directly distinguish building one prototype
from production at scale and discusses manufacturing plans and delivery timing.
The program example below retrieves the original interview-format passage at
rank 1. These are useful concrete demonstrations, not proof of broad coverage.

Next evaluation work should add independently reviewed passage-level labels and
previously unseen queries before comparing retrieval changes. Any new labels
belong in a new suite version; retain the current run as a development baseline.
No re-ranking, corpus change or label adjustment was performed to improve these
numbers.

## Complete query and ranked context trace

**Query:** What happens during the ten minute accelerator interview, and which founders need to attend the conversation?

**Filters:** {'scope': 'program_guidance', 'top_k': 5, 'corpus_release_id': 'ms2-local-v2', 'profile_id': 'yc_public_guidance'}. No source-ID allowlist or sector prefilter.

Every returned chunk is listed below in its actual order, with its score and exact text digest. Displayed source text is a short verbatim excerpt, capped at 25 words total per source URL across this report. Complete unchanged passage texts are in local results.json; they are not redistributed in Git.

### Rank 1 — YC05

[YC Interview Guide](<https://www.ycombinator.com/interviews>); cosine similarity 0.511984; original.

- Chunk: chunk_1cc01b13fca04f7ceaa69559.
- Exact context SHA-256: ed7d6ab19c3dd6865c3225d493fa766eaa04ecd45612c82e2477e42acfcd12c5.
- Normalized source content hash: 32bcbb4a3ec324e7338d21d8672c05113990d73cafb6797e81cf7bd3387f43c5.
- Locator: section index 1; page None; word span 0–37.

> YC interviews are 10-minute conversations over Zoom. All founders should be present on the call. Expect 2-3 YC Partners to

### Rank 2 — YC05

[YC Interview Guide](<https://www.ycombinator.com/interviews>); cosine similarity 0.384864; original.

- Chunk: chunk_328ab73f90afe76d8b79590a.
- Exact context SHA-256: 5cff2fd1dc52dd47e494dc21363a9dfb043ff9d2d7a72616f9aeec29ba24abeb.
- Normalized source content hash: 32bcbb4a3ec324e7338d21d8672c05113990d73cafb6797e81cf7bd3387f43c5.
- Locator: section index 7; page None; word span 0–167.

> If you’re already launched, you

### Rank 3 — YC01

[How to Apply to Y Combinator](<https://www.ycombinator.com/howtoapply>); cosine similarity 0.383474; original.

- Chunk: chunk_8e3eb222a7ce37e787f49e3c.
- Exact context SHA-256: 3f1178a0478e40ebc0821fec08f68f13075d1ab40d353b3548289ebf0ff714ec.
- Normalized source content hash: d2baa992620383bdf3de49a48a4d584ed71b628c29ad1226611a3d022bb55c43.
- Locator: section index 0; page None; word span 0–220.

> Probably the biggest thing people don’t understand about the process is the importance of expressing yourself clearly. Every year we

### Rank 4 — YC05

[YC Interview Guide](<https://www.ycombinator.com/interviews>); cosine similarity 0.337374; original.

- Chunk: chunk_42d7dc505b21a0610d194c10.
- Exact context SHA-256: 1b674096604dcfc3f0b6356dd5fed0363bd9cfde5308605a4f76832bb6f6d8ca.
- Normalized source content hash: 32bcbb4a3ec324e7338d21d8672c05113990d73cafb6797e81cf7bd3387f43c5.
- Locator: section index 10; page None; word span 0–25.

Further quotation omitted to keep the per-source excerpt budget; the chunk ID/digest identifies its full local text.

### Rank 5 — YC05

[YC Interview Guide](<https://www.ycombinator.com/interviews>); cosine similarity 0.324884; original.

- Chunk: chunk_7ced3feb8e000798c11114df.
- Exact context SHA-256: e4a8145e5630f8af5dc038ff3efd95467ff7f7bcc15cd58b445560f83c1d676f.
- Normalized source content hash: 32bcbb4a3ec324e7338d21d8672c05113990d73cafb6797e81cf7bd3387f43c5.
- Locator: section index 6; page None; word span 0–95.

Further quotation omitted to keep the per-source excerpt budget; the chunk ID/digest identifies its full local text.

## Interpretation and limits

- Inherited corpus-specific development cases; not held-out or independently expert labelled.
- Hit@k and MRR@k measure the first original chunk from a labelled relevant source, not passage entailment.
- Unlabelled sources and team cards are unjudged, not irrelevant; sparse labels do not support precision/recall claims.
- Passage anchors are a separate lexical development heuristic, not a semantic judge.
- No expected-source allowlist, sector prefilter, reranking, LLM generation or applicant assessment is used.
- SQLite exact cosine retrieval does not establish pgvector parity, latency at scale, or live interview quality.
- Full passages remain in ignored local results. Public accessibility does not establish redistribution rights.

A retrieved passage supplies public context; it cannot verify a founder's claims. The model or controller still chooses interview questions. Retrieval is one input to that decision.

## Verification scope

- 18 credential-free focused tests passed; Ruff passed for the new evaluator,
  CLI and tests. Tests cover miss-sensitive metric arithmetic, source-versus-
  passage distinction, derived cards, invalid hashes, private/profile/release
  leakage, no source prefilters, safe excerpts, preregistration, retained failures
  and refusal to overwrite.
- An independent code review found no actionable metric/provenance/offline issue.
- Runtime package versions: sentence-transformers 5.7.0, torch 2.14.1, numpy 2.2.6.
- This run used SQLite exact cosine scoring. It does not establish PostgreSQL/
  pgvector equivalence, container/Cloud Run operation, or live model judgment.
- Full local results SHA-256: e1762f629ceede457feac0ce0751755ddd0dc0f9fb4c8cd6978230dcbf516db0.
