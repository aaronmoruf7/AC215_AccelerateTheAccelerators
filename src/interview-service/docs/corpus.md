# Corpus, collection, and retrieval

The implemented corpus uses three isolated scopes: `program_guidance`, `shared_knowledge`, and `venture_private`. Program lookups require an exact profile ID; private lookups require the current session ID. Source allowlists and sector filters are applied before returning results. General knowledge remains usable across sectors; material from another institution cannot enter the YC program scope. Public guidance supplies context for investigation and is never applicant evidence.

## Tracked inputs and generated assets

The source inventory is `resources/corpus/sources.yaml`; the six labeled authored
cards are in `resources/corpus/cards/operational.yaml`. Both are tracked source
resources and ship with a fresh clone and source handoff. Edit these files for
future corpus versions. `data/` holds downloaded raw/normalized sources, caches,
runtime databases, and frozen release assets; it is not the canonical location
for new inventory or card edits.

The path helpers accept explicit inventory/card paths first. Existing inputs in
a nondefault external data directory are honored next; otherwise they use the
asset root's canonical resources. Legacy default `data/sources.yaml` and
`data/cards/` are supported only when the corresponding canonical resources are
absent. This preserves older/custom deployments without letting stale default
copies shadow tracked edits. See [integration paths](integration.md#keep-assets-and-generated-data-separate).

A fresh checkout can run the scripted card demo or collect current originals.
Exact `ms2-local-v2` replay still needs its manifest and matching frozen snapshot
tree. Frozen snapshots retain their internal `inventory/sources.yaml` and
`cards/operational.yaml` layout and hashes; this source-resource migration does
not rewrite that historical corpus.

## Current expansion, 19 October 2026

The current inventory, `ms2-public-v2`, contains **20 original sources and the 6 existing team-authored cards**. All 20 sources were fetched and parsed in the recorded collection. The frozen release [`ms2-local-v2`](../data/releases/ms2-local-v2.json) contains **199 selected chunks: 193 original-source chunks and 6 derived-card chunks**. Its release digest is `7902fd94e78fde13c9be87fcebae292600300d53127d27f1fef3b0cadd203c74`. It pins the snapshot bytes, source metadata, selection/chunking settings, and MiniLM model revision; source count alone does not identify the data a run used.

This is a targeted addition of eight public primary sources, not a broad crawl. The sources add metric definitions, business-model mechanisms, a public investor framework, and contrasting firsthand cases. A larger corpus is not automatically better: redundant advice, irrelevant passages, and familiar success stories can displace useful context. Selection therefore favors complementary reasoning and explicit limits over document count.

| Addition | Selected chunks | Contribution and applicability |
|---|---:|---|
| FUND01 — [a16z, 16 Startup Metrics](https://a16z.com/16-startup-metrics/) (2015-08-21) | 20 | Distinguishes bookings, revenue, GMV, margins, cohorts, acquisition cost and burn. Historical investor definitions require a venture-specific period, denominator and business model. |
| FUND02 — [Bessemer, Roadmap: 10 laws of cloud](https://www.bvp.com/atlas/10-laws-of-cloud) (2019-06-19) | 10 | Selected sections cover repeatable sales, cash, retention, CAC payback, meaningful usage and financing milestones. Cloud/SaaS benchmarks are not gates for pre-revenue, hardware or biotech ventures. |
| FUND03 — [NFX, Growth Frameworks For Your Marketplace](https://www.nfx.com/post/marketplace-expansion-framework) (2021-05) | 13 | Supply/demand constraints, liquidity and geographic network effects. Intended for marketplaces; a network-effect claim still needs evidence from the applicant. |
| INV01 — [Sequoia, The Arc PMF Terrifying Questions Framework](https://sequoiacap.com/article/pmf-framework-2) (2025-02-12) | 12 | Founder advantage, customer problem intensity, changed behavior and willingness to pay. This is public company-building guidance, not an internal scorecard; illustrative conversation counts and market ambitions are not universal requirements. |
| CASE01 — [Rahul Vohra / First Round Review, Superhuman PMF case](https://review.firstround.com/how-superhuman-built-an-engine-to-find-product-market-fit/) (2018-11-12) | 18 | Founder-reported segmentation, user surveys and product iteration. The survey threshold is not a universal PMF test, and segmentation changes the denominator. |
| CASE02 — [Bessemer, Shopify Series A memo with later annotations](https://www.bvp.com/memos/shopify) (memo dated 2010-10-12) | 14 | Connects an investment hypothesis to customers, economics, competition and risks. Later commentary is interleaved with the original memo; the title and interpretation limit warn against treating every passage as contemporaneous 2010 evidence. |
| CASE03 — [YC, Poppy founder shutdown interview](https://www.ycombinator.com/blog/what-shutting-down-your-startup-feels-like-avni-patel-thompson-of-poppy-with-kat-manalac) (2019-01-30) | 16 | A counterexample involving experiments, operational constraints, runway and shutdown. Customer appreciation can coexist with an unsustainable business; one retrospective cannot establish failure base rates. |
| CASE04 — [YC, Peter Reinhardt on Segment's PMF](https://www.ycombinator.com/blog/peter-reinhardt-on-finding-product-market-fit-at-segment) (2018-09-06) | 22 | Failed initial products, observed behavior, discovery and a later pivot. Developer-tools context and survivor bias limit transfer to another venture. |

All eight additions use `shared_knowledge`, including the YC-hosted founder cases. Their publisher does not make them YC admissions policy. `knowledge_type`, `source_role`, `topics`, business-model applicability and case metadata travel with retrieved chunks. Business-model labels describe context; they are not an automatic eligibility filter. Cases suggest hypotheses or questions, never facts about the applicant. Differing definitions, such as the treatment of acquisition cost within LTV/CLTV, must remain attributed to their source.

Public accessibility does not establish redistribution permission. Rights for the new sources remain unassessed; complete raw and normalized snapshots remain local and ignored by Git. The release manifest contains metadata and hashes, not the source bodies. Source-only handoffs therefore do not carry enough bytes to replay this exact release: transfer reviewed snapshots separately when permitted, or recollect and freeze a new release if the content changes. The six cards remain separately labeled development material; this expansion does not confer expert validation on them.

## Development retrieval checks

`scripts/corpus_checks.py` exercises the frozen release using **real pinned MiniLM embeddings**, with no paid LLM calls. The broad queries search the full applicable public scope without an expected-source allowlist: shared-knowledge originals compete with the cards, while the program query uses its exact profile. The output records query text, filters, actual passages, scores, source/release provenance, expected-source presence and explicit passage anchors. Scope, profile and release checks reject unrelated or private context.

These are corpus-specific development checks, not held-out evaluation. Source presence plus text anchors is a transparent suitability heuristic, not a semantic judge, expert relevance label, or proof that retrieval improves interview decisions. The recorded v2 result is described below and in [verification](verification.md). Inspect the generated result and any `needs_review` entries rather than treating a completed run as a successful one.

```sh
uv run --extra embeddings python scripts/corpus_checks.py \
  --release data/releases/ms2-local-v2.json \
  --database-url sqlite:///:memory: \
  --output evidence/corpus_checks.json
```

Use a new output path or explicit `--overwrite` for another run. The output includes source passages and is a local ignored artifact, omitted from source-only handoffs. PostgreSQL/pgvector and live interview-provider behavior are separate verification steps.

## Historical baseline, 18 October 2026

All **12 registered original sources were fetched and parsed successfully**. The pipeline indexed **68 selected source chunks and 6 separately labeled team-authored development cards**. This execution used SQLite and `demo-token-hash@v1-d384`. It verifies actual source collection, scoped retrieval, provenance, and pipeline wiring. It does **not** establish semantic embedding quality, live pgvector operation, live LLM behavior, or expert validation of the question cards.

| Original source | Active chunks | Collection / parse / index |
|---|---:|---|
| YC01 — How to Apply to Y Combinator | 8 | succeeded |
| YC02 — FAQ | 4 | succeeded |
| YC04 — Essential Startup Advice | 6 | succeeded |
| YC05 — Interview Guide | 7 | succeeded |
| YC07 — Startup School transcript | 6 | succeeded |
| GEN01 — Sequoia business-plan guidance | 5 | succeeded |
| BIO01 — FDA preclinical research | 1 | succeeded |
| BIO02 — FDA clinical research | 6 | succeeded |
| HW01 — Kickstarter prototype/manufacturing plan | 5 | succeeded |
| HW02 — Kickstarter hardware rules | 2 | succeeded |
| AI01 — Google Rules of ML | 10 | succeeded |
| AI02 — NIST AI 600-1 | 8 | succeeded |

The manifest records individual fetch, parse, substantive-text check, index, and retrieval-check statuses with timestamps and errors. `text_verified` explicitly means an automated substantive-length check, **not human verification**. A source can be indexed without being returned by the recorded retrieval examples; those states remain distinct. No optional source was added to inflate the corpus.

Evidence without full source text is in `evidence/source_manifest.json`, `evidence/ingestion_summary.json`, and `evidence/retrieval_examples.json`. Raw HTML/PDF, normalized source bodies, vectors and session databases are local runtime data. The sources' public accessibility does not establish redistribution rights; rights are unassessed unless the inventory identifies a notice. Cards are project authored and retain parent-source identities and interpretation limits.

## Run and inspect

```sh
# Actual network collection, then explicit offline hash-vector indexing:
uv run python -m interviewer.ingest --collect --demo

# Re-index existing local snapshots without another network fetch:
uv run python -m interviewer.ingest --demo

# Collection only (does not require model weights or PostgreSQL):
uv run python -m interviewer.ingest --collect-only

# Real embeddings and pgvector (use an independently reachable PostgreSQL URL):
DATABASE_URL=postgresql://interviewer:YOUR_LOCAL_PASSWORD@localhost:5432/interviewer \
  uv run --extra postgres --extra embeddings python -m interviewer.ingest --collect

# Or run ingestion inside Compose's internal network (no host DB port is published):
docker compose run --rm ingest

uv run pytest tests/test_storage.py tests/test_retrieval.py -q
```

In the historical baseline, the verified local command was `.venv/bin/python -m interviewer.ingest --demo`. Its 12 focused retrieval/storage tests passed, including scope/program/session isolation, idempotence, replacement of old content, provenance locators, YC05 extraction, compare-and-swap conflicts, revision history, restart persistence, and a cross-process session lock. This is a historical test count, not the current suite size. PostgreSQL and SentenceTransformers require their explicit extras and fail visibly when unavailable. There is no automatic downgrade to hash vectors.

A separate `scripts/semantic_smoke.py` run also succeeded using the pinned MiniLM model and SQLite: 68 original source chunks plus 6 cards were embedded into 384 dimensions. The hardware query returned the labeled hardware card and original HW01 passages. `evidence/semantic_retrieval.json` records the actual passages and scores. This verifies real local embeddings and vector retrieval, not PostgreSQL operation or a retrieval-quality benchmark.

`data/ingestion_report.json` contains a local query-to-context example with source text. The local metadata-only evidence records six queries and actual chunk IDs, sources, section/page locators, hashes and scores. For example, the interview-format query retrieves YC05's **The Basics** with the actual 10-minute Zoom description. A separate early-stage query retrieves YC02; a preclinical query retrieves BIO01/BIO02; a deployment-evaluation query retrieves NIST passages. These are developer checks, not a human-labeled benchmark or evidence of retrieval's causal benefit to interview quality. Generated evidence is ignored by Git and omitted from source-only handoffs; share reviewed files separately when needed.

## Extraction and selection

`resources/corpus/sources.yaml` is the tracked source inventory and selection configuration. Missing publication dates stay missing; month-only dates retain their precision, and collection time is separate. Ordinary HTML normalization retains section headings and text, removes navigation and scripts, and recognizes YC FAQ question/answer boundaries. YC05 has an explicit adapter for `data-page` JSON → `props.htmlContent`; missing schema or a title-only body raises an error. The baseline guide contained 5,406 substantive characters. Selected sections include interview format, progress, proposition, stage-conditional users/metrics, challenges, demos, and founder participation.

The v2 HTML extractor adds opt-in exact paragraph deduplication and minimum section lengths for Sequoia's repeated responsive layout, without rewriting the source's wording. Timestamp-window selection bounds the Poppy and Segment transcripts, retains speaker/timestamp text, and rejects a configured window with no matching turns. Source section selection and chunk caps then limit the indexed material. The Shopify page's retrospective annotations remain present with an explicit source-level warning; they have not been independently dated or separated into a reconstructed original memo. Charts and images are not silently treated as extracted numerical evidence.

PDF extraction preserves **one-based PDF page numbers**, which can differ from printed page labels. NIST pages 27, 34, 35 and 53 were selected for representative testing, deployment conditions, provenance and benchmark limitations. Tables are extracted as text; column integrity has not been validated for numerical use, so the source limit forbids relying on extracted tables for quantitative claims. The source is a general voluntary framework, not a program scorecard.

Chunking is section based with deterministic nonoverlapping word spans, currently capped at 220 words per chunk. Source-specific section/page selection and caps bound the initial corpus. Spans identify normalized section words, not positions in the original HTML bytes. Complete normalized snapshots remain available locally for changing the selection policy. Changing chunking parameters changes the documented chunk identity; content hashes and previous inactive vector rows remain available for version inspection.

## Extending the architecture

`EmbeddingBackend` exposes `model_id`, `dimension`, `mode`, and `embed(texts)`. `RetrievalService` accepts an explicit embedding backend and database URL; SQLite cosine search supports the local demo, while PostgreSQL uses the pgvector cosine operator over scoped rows. This small corpus uses exact vector search; an ANN index is a future scale optimization. The hash backend is deterministic token hashing, with no claim of semantic understanding.

The production baseline is `sentence-transformers/all-MiniLM-L6-v2`, pinned to [the verified upstream commit c9745ed](https://huggingface.co/sentence-transformers/all-MiniLM-L6-v2/commit/c9745ed1d9f207416be6d2e6f8de32d1f16199bf). Its first use downloads weights. `SENTENCE_TRANSFORMERS_HOME` controls the model cache, and Compose preserves that cache. A custom `EMBEDDING_MODEL` must specify its own `EMBEDDING_REVISION`. Document and query embeddings share the same model ID and dimension; mismatched dimensions fail instead of mixing spaces.

Each vector key combines chunk identity and embedding model revision. Re-ingestion atomically deactivates an old document version for that model and session, then upserts the current chunks. It does not duplicate active rows. Changing model revisions creates a separate vector space; queries only search the configured space. Failed fetches do not count old snapshots as current successes. The collector exits with a nonzero status for incomplete collection while retaining individual success/failure records.

Add a source by updating the inventory, selecting its scope/program/sector, recording limitations and rights, and collecting it. Add a new extractor only when the source's format requires one; it must produce section/page-labeled text and reject insubstantial responses. Derived cards stay separate from originals. No evaluation fixture, expected answer branch or label belongs in this index.

Session persistence uses `Storage.create/get/save/history/session_lock`. `save` performs atomic revision compare-and-swap, and each accepted revision has a full immutable history entry. SQLite uses per-session file locks; PostgreSQL uses session-level advisory locks on an autocommit connection. Locks span model calls to serialize one session, but no database transaction remains open during external inference. These local-session boundaries are not user authentication.

## Coverage and gaps

| Investigation need | Existing context | Remaining boundary |
|---|---|---|
| Clear proposition and user | YC01, YC05, GEN01 | Does not verify applicant claims |
| Early learning and manual delivery | YC04, YC07, manual-learning card | Reuse and transfer still need concrete founder evidence |
| Effort versus elapsed time | Team-authored metric-definition card, contextual YC07 parent | Labor hours cannot be inferred from headcount × elapsed weeks |
| Prototype versus fulfilled delivery | HW01/HW02 and hardware card | Sources cannot establish applicant refundability or fulfilled-unit count |
| Preclinical versus human evidence | BIO01/BIO02 and preclinical card | No modality-specific clinical/regulatory diligence |
| Benchmark versus deployed performance | AI01/AI02 and ML card | No proof of applicant unit economics, safety or defensibility |
| Comparable financial and growth metrics | FUND01, FUND02 | Definitions, cohorts, periods and business-model fit still need checking |
| Marketplace liquidity and expansion | FUND03, CASE03 | Analogy does not prove local network effects or viable economics |
| Problem, behavior and payment hypotheses | INV01, CASE01, CASE04 | Public frameworks and selected retrospectives are not universal PMF gates |
| Investor reasoning and explicit risks | CASE02 | Selected successful memo with later hindsight; not an unbiased investment rubric |

The cards are development operationalizations, not expert-certified knowledge or official interview questions. General sources can inform targets and interpretations but cannot create a company-supporting claim. No representative real-applicant interview dataset, expert-labeled trajectory collection, admissions outcome model, fine-tuning, or live external research during interviews is claimed.

The next targeted knowledge gaps are **bottom-up market sizing** and a **more systematic set of failed or inconclusive venture cases**. Poppy adds one useful counterexample but does not remove selection bias. Add these later only with clear applicability, extraction/provenance review and retrieval-quality checks that also protect existing coverage; collecting more sources alone is not a quality improvement.

## Frozen local releases

`python -m interviewer.corpus_release freeze --release-id ms2-local-v2` freezes
already-collected raw files, normalized documents, source inventory and labeled
team cards. It does not fetch the web. The small JSON manifest records file
hashes, selected chunk identities, chunk settings and the exact embedding-model
commit; complete bytes stay in ignored `data/runtime/corpus-releases/<id>/`.

Verification checks every file and derived chunk descriptor before loading a
model or writing the index. Replay refuses changed files or mismatched settings.
Reusing a release name with changed content fails; collect intentionally and
choose a new release ID. Each public chunk carries release ID/digest, with its
database identity and queries scoped to that release. Replaying an old release
does not deactivate another release or private session data. Unbound legacy
queries do not silently search frozen releases.

`ms2-local-v1` remains a historical 12-original-source / 6-card release with 74
selected chunks. It is not relabeled or overwritten by the 20-source v2
expansion. Runs must record the release they actually replayed.

Each session records its retrieval release at preparation. If the server is
reconfigured to another release, a later public lookup for that session fails
with instructions to restore the recorded release or prepare a new session.
Private lookups and read-only archived graphs are unaffected.

`make rag-demo` verifies/replays the selected release with real MiniLM embeddings
and saves three full query-to-context examples. `make local-stage` adds the
ten broad corpus checks and interview/evaluation/graph demonstrations. Set `CORPUS_RELEASE_MANIFEST` to pin
the app to the same release. See [local demo and handoff](local-demo.md) for
fresh-checkout collection versus exact-snapshot replay and the container data
contract. SQLite exact cosine is verified locally; PostgreSQL/pgvector still
needs the teammate's execution.

The v2 run passed 10/10 broad top-five development checks. Expected passages for
retention and Sequoia's four-question framework first appeared at ranks 5 and 4;
the other eight checks matched within the top three. The interview generally
requests three results, so the top-five pass does not certify every interview
lookup. Keep this limitation visible when demonstrating the expansion. The
initial 9/10 run is retained: its Sequoia check had targeted a different article,
and the check was corrected to match the selected source without changing the
frozen data or ranking. See [verification](verification.md) and the saved actual
query-to-passage artifacts for details.
