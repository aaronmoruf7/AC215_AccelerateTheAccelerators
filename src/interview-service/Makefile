UV ?= $(shell command -v uv 2>/dev/null || echo .tools/bin/uv)
PORT ?= 8000
HANDOFF_ARGS ?=
RELEASE_ID ?= ms2-local-v2
RELEASE ?= data/releases/$(RELEASE_ID).json
DEMO_OUT ?= evidence/local-stage-v2
LABELS ?= config/rag_evaluation.yaml
RAG_EVAL_OUT ?= evidence/ms3-rag-evaluation
PNPM ?= pnpm
MS4_PORT ?= 8002
# Local development commands always use this checkout, even before editable install.
export PYTHONPATH := $(CURDIR)/src$(if $(PYTHONPATH),:$(PYTHONPATH))

.PHONY: setup demo demo-semantic demo-pinned question-map api test lint collect ingest evidence containers handoff freeze-release verify-release rag-demo rag-evaluate corpus-checks contrast-demo local-stage ms4 ms4-demo ms4-stop test-coverage browser-setup test-browser test-ui-state
setup:
	$(UV) sync --frozen
demo:
	INTERVIEW_MODE=demo EMBEDDING_BACKEND=hash $(UV) run --frozen uvicorn interviewer.api:app --host 127.0.0.1 --port $(PORT)
demo-semantic:
	INTERVIEW_MODE=demo EMBEDDING_BACKEND=sentence_transformers SENTENCE_TRANSFORMERS_HOME=data/cache/embeddings HF_HOME=data/cache/huggingface $(UV) run --frozen --extra embeddings uvicorn interviewer.api:app --host 127.0.0.1 --port $(PORT)
demo-pinned:
	CORPUS_RELEASE_MANIFEST=$(RELEASE) INTERVIEW_MODE=demo EMBEDDING_BACKEND=sentence_transformers SENTENCE_TRANSFORMERS_HOME=data/cache/embeddings HF_HOME=data/cache/huggingface $(UV) run --frozen --extra embeddings uvicorn interviewer.api:app --host 127.0.0.1 --port $(PORT)
api:
	$(UV) run --frozen uvicorn interviewer.api:create_headless_app --factory --host 127.0.0.1 --port $(PORT)
question-map:
	INTERVIEW_MODE=live INTERVIEWER_LLM_PROVIDER=google_vertex GEMINI_MODEL=$${GEMINI_MODEL:-gemini-3.5-flash} EMBEDDING_BACKEND=sentence_transformers SENTENCE_TRANSFORMERS_HOME=data/cache/embeddings HF_HOME=data/cache/huggingface $(UV) run --frozen --extra google --extra embeddings uvicorn interviewer.api:app --host 127.0.0.1 --port $(PORT)
test:
	$(UV) run --frozen pytest -q
test-coverage:
	$(UV) run --frozen pytest -q --cov=interviewer --cov-branch --cov-report=term --cov-report=xml --cov-report=html --cov-fail-under=50
browser-setup:
	cd tests/browser && $(PNPM) install --frozen-lockfile && $(PNPM) exec playwright install chromium
test-browser:
	cd tests/browser && $(PNPM) test
test-ui-state:
	node --test tests/session_state.test.cjs tests/reviewer_summary.test.cjs
ms4-demo:
	MS4_PORT=$(MS4_PORT) docker compose -f compose.ms4.yaml up --build --wait
ms4:
	MS4_PORT=$(if $(filter command line,$(origin PORT)),$(PORT),$(MS4_PORT)) docker compose -f compose.ms4.yaml up --build --wait
ms4-stop:
	docker compose -f compose.ms4.yaml down
lint:
	$(UV) run --frozen ruff check src tests scripts
collect:
	$(UV) run --frozen python -m interviewer.ingest --collect --demo
ingest:
	$(UV) run --frozen python -m interviewer.ingest --demo
evidence:
	$(UV) run --frozen python scripts/demo_trace.py
freeze-release:
	$(UV) run --frozen python -m interviewer.corpus_release freeze --release-id $(RELEASE_ID) --manifest $(RELEASE)
verify-release:
	$(UV) run --frozen python -m interviewer.corpus_release verify --release $(RELEASE)
rag-demo:
	SENTENCE_TRANSFORMERS_HOME=data/cache/embeddings HF_HOME=data/cache/huggingface $(UV) run --frozen --extra embeddings python scripts/rag_demo.py --release $(RELEASE) --database-url sqlite:///data/runtime/rag-demo.sqlite --output evidence/rag_demo.json
# Refuses an existing output directory; set RAG_EVAL_OUT for each additional run.
rag-evaluate:
	UV_OFFLINE=1 HF_HUB_OFFLINE=1 TRANSFORMERS_OFFLINE=1 SENTENCE_TRANSFORMERS_HOME=data/cache/embeddings HF_HOME=data/cache/huggingface $(UV) run --frozen --extra embeddings python scripts/rag_evaluation.py --release "$(RELEASE)" --labels "$(LABELS)" --output-dir "$(RAG_EVAL_OUT)"
corpus-checks:
	SENTENCE_TRANSFORMERS_HOME=data/cache/embeddings HF_HOME=data/cache/huggingface $(UV) run --frozen --extra embeddings python scripts/corpus_checks.py --release $(RELEASE) --output evidence/corpus-checks-$(RELEASE_ID).json
contrast-demo:
	SENTENCE_TRANSFORMERS_HOME=data/cache/embeddings HF_HOME=data/cache/huggingface $(UV) run --frozen --extra embeddings python scripts/contrast_demo.py --release $(RELEASE) --output evidence/contrast-demo-$(RELEASE_ID).json
local-stage:
	SENTENCE_TRANSFORMERS_HOME=data/cache/embeddings HF_HOME=data/cache/huggingface $(UV) run --frozen --extra embeddings python scripts/local_demo.py --release $(RELEASE) --output $(DEMO_OUT)
containers:
	docker compose up --build
handoff:
	$(UV) run --frozen python scripts/export_handoff.py $(HANDOFF_ARGS)
