# Build Progress — Yojana Sahayak

Track each phase here. A phase is marked `[x]` only after lint, tests, and acceptance checks pass.

## Phase Checklist

- [x] **Phase 0 — Bootstrap** (`AGENTS.md`, `docs/PROMPTS.md`, root `uv` project + `agent/`, `gateway/`, `config/models.yaml`, `docker-compose.yml`, `Makefile`, `scripts/tasks.ps1`, `.env.example`, CI, `ADR-001`, `README.md`)
- [x] **Phase 1 — Schemas, Crawler & Parser** (`agent/models/`, `agent/rules/fields.py`, `data/seeds/schemes.yaml`, Playwright crawler, section parser, PyMuPDF)
- [x] **Phase 2 — Chunking, Indexing & Hybrid Retrieval** (`pipelines/chunk/`, `pipelines/index/`, local `BAAI/bge-m3`, Qdrant hybrid BM25+dense, optional reranker, search CLI)
- [ ] **Phase 3 — Free LLM Client, Rule Engine, Drafting & Persona Eval** (`agent/llm/` LiteLLM + Groq/Gemini/Ollama + SQLite cache, `agent/rules/`, `pipelines/rules/`, `evals/`, `eval-smoke`)
- [ ] **Phase 4 — LangGraph Agent & FastAPI `/chat`** (`agent/graph/`, Postgres checkpointer, profile extractor, greedy question planner)
- [ ] **Phase 5 — DSPy Cited Answers** (typed cited sentences, scheme breakdown, citation footer, confidence fallback)
- [ ] **Phase 6 — Multilingual Layer (Hindi & Hinglish)** (`agent/language/`, placeholder locking, `data/glossary/hi.yaml`, canonical value mapping)
- [ ] **Phase 7 — Node Gateway & Telegram Long-Polling (MVP Gate)** (`gateway/`, grammY long-polling, Redis 24h sessions, rate limiting, consent prompt)
- [ ] **Phase 8 — Citation Verifier & Faithfulness Eval (v1)** (`agent/verify/`, NLI/LLM judge, labelling CLI, Cohen's kappa)
- [ ] **Phase 9 — WhatsApp Cloud API & Voice Notes (v1)** (`gateway/` WhatsApp adapter, BullMQ + ffmpeg + Groq Whisper / `faster-whisper`)
- [ ] **Phase 10 — Full Evaluation, Ablations & Docs (v1)** (`evals/reports/`, 5 ablation switches, `docs/architecture.md`, `docs/eval-report.md`)

---

## Phase 0 Summary

### What Was Built

- **Root Python project (`pyproject.toml`, `uv.lock`)**: Single `uv` project (`requires-python = ">=3.11"`) covering `agent`, `pipelines`, and `evals`, configured with `ruff`, `mypy` (strict overrides for `agent.rules.*` and `agent.graph.*`), and `pytest`.
- **Python agent skeleton (`agent/api/`)**: `AgentSettings` (`pydantic-settings`) and FastAPI `GET /health` endpoint with offline `pytest` tests (`agent/tests/test_health.py`) and `agent/Dockerfile`.
- **Node gateway skeleton (`gateway/`)**: Node 20 TypeScript (`strict: true`) Fastify app with `GET /health`, strict ESLint config banning `any`, Vitest unit test (`gateway/tests/health.test.ts`), `package-lock.json`, and `gateway/Dockerfile`.
- **Zero-cost config & docs**: `config/models.yaml` skeleton (Groq, Gemini, Ollama slots with `TODO(verify)` markers), `.env.example`, `.gitignore`, `.github/workflows/ci.yml`, `README.md` (with 16 GB RAM budget), `AGENTS.md`, `docs/PROMPTS.md`, and `docs/decisions/ADR-001-rule-engine-eligibility.md`.
- **Orchestration**: `docker-compose.yml` (`postgres`, `redis`, `qdrant`, `agent`, `gateway`, plus optional `local-llm` Ollama and `observability` Langfuse profiles), `Makefile`, and Windows PowerShell `scripts/tasks.ps1`.

### How to Run (Phase 0)

1. Copy `.env.example` to `.env` (optional for Phase 0; no API keys needed yet).
2. Install dependencies: `uv sync --dev` and `(cd gateway && npm install)`.
3. Run checks: `.\scripts\tasks.ps1 lint`, `.\scripts\tasks.ps1 test`, `.\scripts\tasks.ps1 eval-smoke` (or `make ...`).
4. Start Docker stack (requires Docker Desktop running on Windows): `.\scripts\tasks.ps1 up`.

---

## Phase 1 Summary

### What Was Built

- **Canonical Profile Fields (`agent/rules/fields.py`)**: All 16 canonical fields (`age`, `gender`, `state`, `district`, `rural_urban`, `occupation`, `annual_family_income_band`, `social_category`, `disability`, `disability_percentage_band`, `ration_card_type`, `owns_cultivable_land`, `student_status`, `student_level`, `marital_status`, `num_children`), each with type, allowed values/bands, `is_yes_no`, and `question_template_key`, plus `UserProfile` (`extra="forbid"`).
- **Pydantic Models (`agent/models/`)**: `SchemeMeta` (including `url_hi`), `RawDocument`, `Section`, `ProcessedScheme`, `Chunk`, `Condition` (all 9 operators validated against canonical fields), and `Rule`.
- **Seed Schemes (`data/seeds/schemes.yaml`)**: `pm-kisan`, `pmuy`, and `jmmsy` with both English `url` and Hindi `url_hi`.
- **Polite Playwright Crawler (`pipelines/crawl/`)**: `robots.txt` policy (`RobotsPolicy`), 1 request per 3 s `RateLimiter`, 7-day `max_age_days` URL cache + `sha256` change detection (`FETCHED`/`CACHED`/`CHANGED`/`UNCHANGED`), headless Chromium `PlaywrightFetcher` waiting for JS-rendered scheme sections and expanding FAQ accordions, saving raw HTML/PDF + `meta.json` under `data/raw/<scheme_id>/`.
- **Section & PDF Parser (`pipelines/parse/`, `pipelines/run_ingest.py`)**: Parses `details`, `benefits`, `eligibility`, `exclusions`, `application_process`, `documents`, and `faq` (with `Q:`/`A:` items, `items` list preservation, and per-section `source_url`), extracts `Sources and References` links (`SchemeReference`), extracts text from PDFs via PyMuPDF with a `needs_ocr=True` stub for scanned PDFs, and writes `data/processed/<scheme_id>.json`.
- **Offline Tests & Fixtures**: Saved rendered HTML fixtures (`pipelines/tests/fixtures/{pm-kisan,pmuy,jmmsy}.html`) and unit tests in `agent/tests/test_fields.py`, `agent/tests/test_models.py`, `pipelines/tests/test_crawler.py`, and `pipelines/tests/test_parser.py`.

### How to Run (Phase 1)

1. Install Playwright Chromium once: `uv run playwright install chromium`
2. Crawl & parse all seed schemes: `uv run python -m pipelines.run_ingest` (add `--refresh` to re-check remote pages, or `--parse-only` to re-parse cached `data/raw/` offline).
3. Inspect parsed outputs in `data/processed/<scheme_id>.json`.
4. Run lint & tests: `.\scripts\tasks.ps1 lint` and `.\scripts\tasks.ps1 test` (or `make lint` / `make test`).

### Known Gaps

- Hindi pages (`url_hi`) are stored in `data/seeds/schemes.yaml` and `ProcessedScheme`, while live crawling of `url_hi` is deferred to Phase 6 multilingual testing.
- Scanned/image-only PDFs set `needs_ocr=True` via `run_ocr_stub`; actual OCR integration is deferred unless needed by future PDF seeds.

---

## Phase 2 Summary

### What Was Built

- **Section-Aware Chunker (`pipelines/chunk/chunker.py`)**: Splits `data/processed/*.json` into 200–400 token chunks on FAQ Q&A, bullet item, and sentence boundaries with deterministic IDs (`<scheme_id>#<section>-<n>`), scheme/section context headers, and full provenance (`source_url`, `state`, `lang`).
- **Local Embeddings & Disk Cache (`agent/retrieval/embeddings.py`)**: `Embedder` protocol, `BgeM3Embedder` (`BAAI/bge-m3` on CPU with normalized cosine vectors and SQLite `DiskEmbeddingCache` under `data/cache/embeddings/`), plus deterministic offline `FakeEmbedder`.
- **Multilingual Sparse BM25 (`agent/retrieval/bm25.py`)**: Unicode Latin + Devanagari tokenizer (`tokenize_multilingual`), JSON-persisted `BM25Index`, and metadata filtering (`scheme_id`, `state`, `section`, `lang`).
- **Optional Reranker & Hybrid Retriever (`agent/retrieval/reranker.py`, `agent/retrieval/retriever.py`)**: `BgeReranker` (`BAAI/bge-reranker-v2-m3` on CPU, toggleable via `ENABLE_RERANKER` / `--no-rerank`), Reciprocal Rank Fusion (`k=20` -> `top_n=5`), configurable `min_dense_score` / `min_retrieval_score` returning `status="no_answer"` below threshold.
- **Indexer & Search CLI (`pipelines/index/indexer.py`, `pipelines/run_index.py`, `agent/retrieval/search.py`)**: Supports both Docker Qdrant (`QDRANT_URL`) and embedded local Qdrant (`--qdrant-path` / `QDRANT_PATH`), deterministic UUIDv5 upserts, and CLI search.
- **Offline Tests**: `pipelines/tests/test_chunker.py` and `agent/tests/test_retrieval.py` (in-memory Qdrant + `FakeEmbedder` + `FakeReranker`).

### How to Run (Phase 2)

1. Index processed schemes (using local embedded Qdrant if Docker Desktop is stopped, or omit `--qdrant-path` when `qdrant` is running in Docker):
   `uv run python -m pipelines.run_index --qdrant-path data/cache/qdrant_local --recreate`
2. Search from the CLI (add `--no-rerank` if skipping `BAAI/bge-reranker-v2-m3` download/RAM):
   `uv run python -m agent.retrieval.search "PM Kisan ke liye kaun eligible hai" --qdrant-path data/cache/qdrant_local --no-rerank`
3. Run lint & tests: `.\scripts\tasks.ps1 lint` and `.\scripts\tasks.ps1 test` (or `make lint` / `make test`).

### Known Gaps

- Live acceptance queries ran with `--no-rerank` (BGE-M3 + BM25 RRF) so `BAAI/bge-reranker-v2-m3` (~2.2 GB) did not have to be downloaded yet; reranking logic is covered by unit tests with `FakeReranker` and wired to `BgeReranker` when `ENABLE_RERANKER=true`.
- Docker Desktop was not running during Phase 2 verification, so live indexing used embedded `--qdrant-path data/cache/qdrant_local` rather than `http://localhost:6333`.
