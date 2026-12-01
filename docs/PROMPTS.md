# Build prompts for Antigravity

Work one phase at a time: review the implementation plan, approve with "go", then run verification
before moving to the next phase. Phases 0–7 are the MVP (Telegram demo); 8–10 are v1.

Every phase must obey the zero-cost constraint and rules in `AGENTS.md`. If `docs/PLAN.md` exists
and conflicts with `AGENTS.md`, `AGENTS.md` wins.

---

## Phase 0 — Bootstrap the monorepo

```text
Read AGENTS.md. Phase 0: bootstrap the monorepo.

Create the folder layout from AGENTS.md with minimal working skeletons:
- Root uv project (pyproject.toml) covering agent, pipelines, evals; FastAPI app in agent/api/
  with GET /health; pytest + ruff + mypy configured.
- gateway/: Node 20 + TypeScript strict + Fastify with GET /health, eslint + vitest configured.
- config/models.yaml skeleton with TODO(verify) placeholders for Groq, Gemini, and Ollama.
- docker-compose.yml with qdrant, postgres, redis, optional langfuse, optional ollama, agent, and
  gateway services.
- Makefile and scripts/tasks.ps1 with targets: up, down, lint, test, eval-smoke (exit 0 placeholder).
- .env.example listing zero-cost variables (GROQ_API_KEY, GEMINI_API_KEY, TELEGRAM_BOT_TOKEN,
  LLM_MODE, DB/Redis/Qdrant URLs, optional Langfuse/Bhashini/WhatsApp). .gitignore covering .env,
  data/raw/, data/processed/, model/SQLite caches.
- GitHub Actions CI running lint + test for both Python and Node.
- README.md with setup and 16 GB RAM budget; docs/PROGRESS.md with checklist of phases 0–10;
  docs/decisions/ADR-001-rule-engine-eligibility.md.

Acceptance: `docker compose config` validates; agent and gateway /health return ok; lint and test
pass offline with no API keys.
Show me the implementation plan first.
```

## Phase 1 — Schemas, crawler, parser

```text
Phase 1 (pipelines/, agent/rules/fields.py, agent/models/).

1. Pydantic models: SchemeMeta, RawDocument, Section, Chunk, Rule (requires/excludes/evidence/
   last_verified) and the canonical profile fields in agent/rules/fields.py, each with type,
   allowed values or bands, and a question template key.
2. data/seeds/schemes.yaml: the list of schemes to crawl (scheme_id, name, myScheme URL,
   level, state). Create it with 3 example entries and a comment; user will fill in the rest.
3. Crawler (Playwright): reads the seed file, respects robots.txt, 1 request per 3 s, caches
   by URL, stores raw HTML/PDF in data/raw/ with fetched_at and sha256. Re-running skips
   unchanged pages.
4. Parser: splits scheme pages into sections (details, benefits, eligibility, exclusions,
   application process, documents, FAQ); PDFs via PyMuPDF; mark scanned PDFs for OCR (stub).
   Output data/processed/<scheme_id>.json.

Tests use saved HTML fixtures, no network. Acceptance: running the pipeline on the 3 seed
schemes produces processed JSON with non-empty eligibility sections.
Show me the implementation plan first.
```

## Phase 2 — Chunking, indexing, hybrid retrieval

```text
Phase 2 (pipelines/index/, agent/retrieval/).

- Section-aware chunking, 200–400 tokens, split long sections on sub-headings or list items.
  Deterministic chunk ids: <scheme_id>#<section>-<n>. Full metadata: scheme_id, section,
  source_url, state, lang.
- Local embeddings: BAAI/bge-m3 via sentence-transformers on CPU (disk-cached to save RAM/time).
- Index into Qdrant: dense BGE-M3 vectors (cosine) + sparse BM25; payload filters on
  scheme_id, state, section, lang.
- Retriever interface: retrieve(query, filters, k=20) → reciprocal rank fusion → optional CPU
  rerank with BAAI/bge-reranker-v2-m3 (switchable off on slow machines) → top 5 with scores.
  Return "no_answer" below a configurable threshold.
- CLI: `uv run python -m agent.retrieval.search "PM Kisan ke liye kaun eligible hai"` prints top chunks.

Tests: a tiny in-memory fixture corpus; check filters, fusion order, and threshold behaviour.
Acceptance: Hindi, English and Hinglish queries about a seeded scheme return its eligibility
chunk in the top 3.
Show me the implementation plan first.
```

## Phase 3 — Free LLM client, rule engine, rule drafting, persona eval

```text
Phase 3 (agent/llm/, agent/rules/, pipelines/rules/, evals/).

- LiteLLM client (agent/llm/): reads config/models.yaml (never hardcoded model IDs), token-bucket
  rate limiter per provider, exponential backoff on 429, fallback order Groq → Gemini → Ollama,
  SQLite disk cache keyed on prompt+model, LLM_MODE=local|free_api switch, and fake client for tests.
- Rule engine: evaluate(profile, rule) → eligible | ineligible | unknown, plus which
  conditions passed/failed/are missing and their evidence chunk ids. Operators: eq, ne, in,
  not_in, lt, lte, gt, gte, between. 100% branch coverage.
- Loader reads only data/rules/verified/*.json and validates against the Rule model.
- Rule drafter: LLM reads a scheme's eligibility + exclusion chunks and writes a draft JSON to
  data/rules/drafts/ with evidence ids. It must only use canonical fields and must list any
  criterion it couldn't map as `unmapped` instead of guessing.
- evals/personas/: generator for synthetic personas + YAML format for hand-written edge cases.
  evals/harness/: run every persona through the rule engine, write a CSV report.
  Wire `eval-smoke` to run 20 personas.

Acceptance: unit tests pass offline; drafting runs on the 3 seed schemes; after user moves one
draft to verified/, the persona report shows its verdicts.
Show me the implementation plan first.
```

## Phase 4 — LangGraph agent + FastAPI

```text
Phase 4 (agent/graph/, agent/api/).

Build the LangGraph graph: normalise → route intent → extract profile → rule engine → unknowns
left and < 6 questions asked? → plan next question → ask user (interrupt, with buttons) → loop;
and the scheme_question branch straight to explain.

- Profile extraction: LLM (via LiteLLM, redacted summary only) with structured output mapped only
  to canonical fields; values it can't map are ignored, never invented.
- Question planner: greedy information gain (unasked field appearing in most unknown schemes),
  max 6 questions, ties broken toward yes/no fields. Each question returns text + button options.
- Keep LLM calls per user turn ≤ 3 (extract, answer, verify).
- Checkpointer in Postgres keyed by user_id so a session resumes after hours.
- FastAPI POST /chat {user_id, channel, text|button_payload, lang_hint} →
  {reply_text, buttons[], citations[], state_summary}.
- "Explain" node may be a stub returning eligible scheme names for now (Phase 5 fills it).

Tests use the fake LLM client. Acceptance: a scripted English conversation for a farmer persona
reaches a verdict in ≤ 5 questions and lists the expected schemes.
Show me the implementation plan first.
```

## Phase 5 — Cited answers

```text
Phase 5 (agent/graph/, agent/llm/).

- DSPy module (configured through LiteLLM) that takes retrieved chunks and rule-engine results
  and writes an English answer where every sentence ends with [n] markers mapped to chunk ids.
  Output is typed: sentences[{text, citation_ids}].
- For each eligible scheme: why the user qualifies (from rule evidence), main benefit,
  documents needed, how to apply. "Possibly eligible" schemes say what would settle them.
- Render citations as a footer: [n] Scheme · Section · short URL.
- Low retrieval confidence → "I couldn't find this in official documents" + the official link.

Acceptance: answers for 5 gold questions contain no sentence without a valid citation id
(automated check in tests).
Show me the implementation plan first.
```

## Phase 6 — Language layer (Hindi, Hinglish)

```text
Phase 6 (agent/language/).

- LanguageService interface: detect(text) → {lang, script}; translate(text, src, tgt);
  transcribe(audio) and synthesize(text) as stubs for now.
- Implementations: LLM translation (via LiteLLM) by default, with optional self-hosted IndicTrans2
  distilled and optional Bhashini free API selected by config. Fake implementation for tests.
- Placeholder locking: citation markers, scheme names and glossary terms are swapped for
  tokens before translation and restored after; test that none are lost or altered.
- data/glossary/hi.yaml with ~30 starter terms (user will extend it). Canonical value mapping so
  "किसान", "kisan" and "farmer" all become occupation=farmer.
- Reply in the user's language and script (romanised Hindi in → romanised Hindi out).

Acceptance: the Phase 4 scripted conversation also passes when run in Hindi and in Hinglish
with the same verdicts.
Show me the implementation plan first.
```

## Phase 7 — Node gateway + Telegram long-polling (MVP gate)

```text
Phase 7 (gateway/ only).

- Internal message type and a ChannelAdapter interface (parse inbound, render outbound).
- Telegram adapter with grammY in long-polling mode by default (no public URL or ngrok needed for
  dev; webhook mode optional behind TELEGRAM_MODE flag), inline keyboards for question buttons,
  /start shows a short consent message in Hindi + English.
- Session in Redis (24 h TTL); calls agent POST /chat; sends a "thinking…" message if the
  agent takes > 1 s.
- Per-user rate limit, structured logs with HMAC-hashed user_id and trace_id forwarded to agent.
- README section: run locally on Windows/Docker using Telegram long-polling.

Acceptance: user can chat with the bot on Telegram in Hindi and get a cited eligibility answer.
Verify lint, tests, and persona eval before moving to Phase 8.
Show me the implementation plan first.
```

## Phase 8 — Citation verifier + faithfulness eval (v1)

```text
Phase 8 (agent/verify/, evals/).

Sentence-level verifier: check each answer sentence against its cited chunk using a small local
NLI model or an LLM judge (through the SQLite cache); drop or rewrite unsupported sentences as
"I couldn't confirm …" and log drops. Add evals for citation faithfulness and precision, calibrated
against evals/faith_labels/ (user will label 200 sentences; provide a small labelling CLI). Report
Cohen's kappa between the verifier and user labels. Add a config flag to toggle verifier off.
Show me the implementation plan first.
```

## Phase 9 — WhatsApp + voice notes (v1)

```text
Phase 9 (gateway/src/adapters/, agent/language/).

WhatsApp Cloud API adapter using Meta's free test number: webhook verification, signature check,
text, reply buttons (max 3) and list messages for questions. No template messages.
Voice notes: download OGG/Opus, convert with ffmpeg, transcribe via Whisper on Groq free tier
with local faster-whisper fallback behind LanguageService.transcribe, queued with BullMQ.
Optional voice reply via synthesize().
Show me the implementation plan first.
```

## Phase 10 — Full evaluation, ablations, docs (v1)

```text
Phase 10 (evals/, docs/).

Run the full eval suite and produce evals/reports/<date>.md with: verdict accuracy,
eligible-scheme recall@10, citation faithfulness, cross-lingual consistency, latency, and LLM
calls per session. Implement the 5 ablations as config switches:
1. translate-then-generate vs direct Hindi
2. verifier on vs off
3. dense vs hybrid retrieval
4. Groq model vs Gemini Flash vs local Ollama model
5. rule engine vs LLM-judged eligibility (eval-only baseline)

Run bulk evals on the local Ollama model or through the SQLite cache to save free-tier quota.
Write docs/architecture.md (diagram + components), update README (< 10 commands + RAM budget),
and draft docs/eval-report.md.
Show me the implementation plan first.
```
