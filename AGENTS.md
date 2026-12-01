# Yojana Sahayak — rules for the coding agent

Multilingual government-scheme eligibility assistant for India. Users chat on Telegram/WhatsApp in
English, Hindi or Hinglish (romanised Hindi); the system asks follow-up questions, decides
eligibility with a deterministic rule engine, and answers with citations to official scheme
documents.

Build progress is tracked in `@docs/PROGRESS.md`, and phase prompts live in `@docs/PROMPTS.md`.
If `@docs/PLAN.md` is added later and conflicts with these rules (especially the zero-cost stack,
free LLM routing, or Telegram long-polling), these rules win.

## Non-negotiable architecture rules

1. **Zero cost (hard constraint):** Use only free tiers, open-source models, and self-hosted tools.
   Never add a dependency requiring a credit card. Every LLM call must work fully offline via a
   local Ollama model.
2. **Eligibility is decided only by the rule engine** (`agent/rules/`). The LLM may extract
   profile facts from user text and write explanations. It must never output an eligibility
   verdict itself. No prompt may ask an LLM "is this person eligible?" (except the ablation
   baseline in `evals/`, clearly labelled).
3. **Rules use only canonical profile fields** defined in `agent/rules/fields.py`. Adding a field
   requires updating that file, its tests, and the question templates.
4. **Rule verdicts are three-valued:** any `excludes` true → ineligible; all `requires` true →
   eligible; any referenced field missing → unknown.
5. **Every factual sentence in an answer carries a citation marker** like `[2]` that maps to a
   chunk with `scheme_id`, `section`, `source_url`. Sentences without support are dropped or
   rewritten as "I couldn't confirm …".
6. **Only rules in `data/rules/verified/` are loaded at runtime.** LLM-drafted rules go to
   `data/rules/drafts/` and are never loaded until a human moves them.
7. **Node does not contain AI logic.** `gateway/` only handles webhooks/polling, channel adapters,
   sessions and queues. All reasoning lives in `agent/`.
8. **Privacy:** never request or store Aadhaar, bank, phone-contact or ID numbers. Sessions
   expire after 24 h (Redis TTL). Logs store hashed user ids and redacted text. Send only redacted
   profile summaries to external free-tier LLMs, never raw chat history with personal details.
9. **Language handling goes through `LanguageService`** (`agent/language/`). No direct calls to
   translation/STT backends from other modules. Citation markers, scheme names, and glossary terms
   are replaced with placeholders before translation and restored after.
10. **Free LLM routing & limits:** Use **LiteLLM** (`agent/llm/`) as the single LLM client; never
    call provider SDKs directly. Read model IDs from `config/models.yaml` (never hardcode them).
    Provider fallback order: Groq free tier → Google Gemini free tier → local Ollama. Enforce
    per-provider token-bucket rate limiting, exponential backoff on HTTP 429, SQLite disk caching,
    an `LLM_MODE=local|free_api` switch, and at most 3 LLM calls per user turn.

## Stack

- **Python:** Python 3.11+ managed via a single root `uv` project (`pyproject.toml` covering
  `agent`, `pipelines`, `evals`), FastAPI, LangGraph, DSPy (via LiteLLM), Pydantic v2, Qdrant,
  Postgres, Redis.
- **Retrieval:** Local `BAAI/bge-m3` embeddings (`sentence-transformers` on CPU, disk-cached) +
  sparse BM25 + optional CPU `BAAI/bge-reranker-v2-m3`.
- **LLM & Voice:** LiteLLM (Groq free tier, Gemini free tier, local Ollama); translation via LLM by
  default with optional IndicTrans2 or Bhashini free API; STT via Whisper on Groq free tier with
  local `faster-whisper` fallback.
- **Gateway:** Node 20 + TypeScript (`strict: true`) + Fastify, grammY (long-polling default for
  dev; webhook optional), WhatsApp Cloud API (Meta free test number), BullMQ.
- **Infra & Observability:** Docker Compose (qdrant, postgres, redis, optional langfuse, optional
  ollama), targeting a 16 GB RAM CPU-only laptop.

## Repo layout (do not invent new top-level folders)

```text
gateway/    Node + TS: webhooks/polling, channel adapters, sessions, queues
agent/      Python: api/, graph/, rules/, retrieval/, language/, verify/, llm/, models/
pipelines/  crawl, parse, chunk, index, rule extraction (offline jobs)
config/     models.yaml and runtime YAML configs
data/       seeds/, raw/, processed/, rules/{drafts,verified}/, glossary/
evals/      personas/, gold_qa/, faith_labels/, harness/, reports/
docs/       PROGRESS.md, PROMPTS.md, PLAN.md (when added), decisions/ (ADRs)
scripts/    cross-platform developer helpers (e.g. tasks.ps1 for Windows PowerShell)
```

## Coding standards

- **Python:** `ruff` + `mypy` (strict on `agent/rules`, `agent/graph`), `pytest`, type hints
  everywhere, Pydantic models at every boundary. Use `pathlib.Path` for cross-platform paths. No
  bare `except`.
- **TypeScript:** `strict: true`, `eslint`, `vitest`. No `any` without an explanatory comment.
- Every external API (LLM, Bhashini, Telegram, WhatsApp, etc.) sits behind an interface with a fake
  implementation used in tests. Unit tests must run offline with no API keys.
- Secrets only via environment variables; keep `.env.example` up to date; never commit `.env`.
- Small, reviewable changes. Don't refactor code outside the current phase's scope.

## How to work

- Work on **one phase at a time** from `docs/PROMPTS.md`. Produce an implementation plan first
  and wait for approval before writing code.
- Stay inside the directories the phase names. If you need to change something outside them,
  say so in the plan instead of doing it silently.
- A phase is done only when: lint and tests pass (`make lint` / `make test` or
  `.\scripts\tasks.ps1`), the phase's acceptance checks pass, and `docs/PROGRESS.md` is updated
  (what was built, how to run it, known gaps).
- When something can't be done without the user (free API keys, choosing schemes, verifying rules
  by hand, Meta test setup), stop and list exactly what is needed.
- Never fabricate scheme facts, eligibility criteria, URLs or model names. If unsure, leave a
  `TODO(verify)` and tell the user.
