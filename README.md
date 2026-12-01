# Yojana Sahayak

Multilingual government-scheme eligibility assistant for India (English, Hindi, and Hinglish).

## Core Principles

- **Zero cost:** Runs purely on free tiers (Groq, Google AI Studio Gemini), open-source CPU models (`BAAI/bge-m3`), self-hosted infra (Qdrant, Postgres, Redis), and offline local Ollama.
- **Deterministic eligibility:** Only `agent/rules/` decides `eligible`, `ineligible`, or `unknown` from human-verified rules in `data/rules/verified/`. LLMs only extract canonical profile facts and write cited answers.
- **Strict citations:** Every factual sentence must carry a `[n]` marker pointing to a retrieved scheme chunk.
- **Thin Node gateway:** `gateway/` handles channel adapters (Telegram long-polling, later WhatsApp), Redis 24h sessions, and BullMQ queues—zero AI logic.

## Prerequisites (Windows & Linux/WSL)

- **Python 3.11+** and [`uv`](https://docs.astral.sh/uv/)
- **Node.js 20+** and `npm`
- **Docker Desktop** (on Windows, use the **WSL2 backend**)
- **Ollama** (optional for `LLM_MODE=local` / offline bulk evals: use the native Windows installer or `docker compose --profile local-llm up -d`)
- Playwright browsers will be installed in Phase 1 (`uv run playwright install chromium`)

## Quickstart (Phase 0)

```powershell
# PowerShell (Windows)
Copy-Item .env.example .env
uv sync --dev
Push-Location gateway; npm install; Pop-Location

.\scripts\tasks.ps1 lint
.\scripts\tasks.ps1 test
.\scripts\tasks.ps1 eval-smoke
```

Using `make` (Linux / macOS / WSL / Git Bash with `make`):

```bash
cp .env.example .env
uv sync --dev && (cd gateway && npm install)
make lint
make test
make eval-smoke
```

Start the Docker stack and check `/health`:

```powershell
.\scripts\tasks.ps1 up
curl.exe http://localhost:8000/health
curl.exe http://localhost:3000/health
.\scripts\tasks.ps1 down
```

Optional Docker profiles (off by default to conserve laptop RAM):

- `docker compose --profile local-llm up -d` — containerized Ollama (prefer native Windows Ollama if already installed)
- `docker compose --profile observability up -d` — self-hosted Langfuse UI at `http://localhost:3001`

## Hardware & RAM Budget (16 GB Laptop, CPU-Only)

Designed to fit comfortably on a 16 GB RAM machine without a GPU:

| Component | Approx. RAM | Notes |
| --- | --- | --- |
| Postgres + Redis + Qdrant | ~0.6–1.0 GB | Small scheme corpus |
| Python `agent` + Node `gateway` | ~0.3–0.5 GB | FastAPI + Fastify |
| `BAAI/bge-m3` embeddings (CPU, Phase 2+) | ~1.5–2.2 GB | Cached to disk after indexing |
| `BAAI/bge-reranker-v2-m3` (CPU, optional) | ~1.5–2.2 GB | Set `ENABLE_RERANKER=false` on tight RAM |
| Local Ollama (4B–8B quantized, optional) | ~3.5–5.5 GB | Needed only for `LLM_MODE=local` / offline fallback |
| Optional Langfuse v2 + DB | ~0.6–1.0 GB | Off by default (`--profile observability`) |
| **Typical total (free API mode)** | **~2.5–4.5 GB** | Leaves ample headroom for OS + browser |
| **Typical total (local Ollama + CPU retrieval)** | **~7.5–11.5 GB** | Disable reranker if RAM is tight |

## Repository Layout

- `agent/` — Python FastAPI service, LangGraph flow, rule engine, hybrid retrieval, LiteLLM client, citation verifier
- `gateway/` — Node 20 TypeScript Fastify gateway, Telegram & WhatsApp adapters, Redis sessions, BullMQ
- `pipelines/` — Offline crawl, parse, chunk, Qdrant index, and rule-drafting jobs
- `config/` — `models.yaml` provider/task routing registry
- `data/` — Seed lists, raw/processed docs, `rules/drafts/` vs `rules/verified/`, Hindi/Hinglish glossary
- `evals/` — Synthetic personas, gold QA, faithfulness labels, eval harness, reports
- `docs/` — [PROGRESS.md](docs/PROGRESS.md), [PROMPTS.md](docs/PROMPTS.md), and `decisions/` ADRs
- `scripts/` — Cross-platform developer helpers (`tasks.ps1` for Windows PowerShell)
