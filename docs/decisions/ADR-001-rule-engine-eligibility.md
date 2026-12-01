# ADR-001: Deterministic Rule Engine Decides Eligibility (Not the LLM)

- **Status:** Accepted
- **Date:** 2026-11-29

## Context

Yojana Sahayak helps citizens across India determine which government welfare schemes they may
qualify for. Eligibility thresholds (age, income bands, land ownership, social category, state,
occupation, disability percentage) are legally defined criteria. Small hallucinations or
probabilistic guesses by an LLM can wrongly exclude an eligible citizen or falsely promise benefits.

At the same time, user messages arrive in unstructured English, Hindi, or Hinglish, and users expect
clear natural-language explanations backed by official scheme documents.

## Decision

1. **Eligibility decisions are strictly deterministic.** All eligibility evaluation runs inside
   `agent/rules/` over structured JSON rules stored in `data/rules/verified/`.
2. **Three-valued semantics:**
   - Any `excludes` condition evaluates to true -> `ineligible`
   - All `requires` conditions evaluate to true -> `eligible`
   - Any referenced canonical profile field is missing -> `unknown`
3. **Canonical fields only:** Rules may reference only the canonical fields defined in
   `agent/rules/fields.py` using operators `{eq, ne, in, not_in, lt, lte, gt, gte, between}`.
4. **LLM responsibilities are strictly bounded:**
   - Extract canonical profile facts from user text.
   - Draft candidate rules into `data/rules/drafts/` during offline ingestion (never loaded at
     runtime without human review and promotion to `data/rules/verified/`).
   - Generate cited natural-language explanations for verdicts produced by the rule engine.
   - Never ask an LLM "is this user eligible?" in production (permitted only as a clearly labelled
     ablation baseline inside `evals/`).

## Consequences

- **Auditability & reproducibility:** Given a profile and verified rule set, verdicts are 100%
  reproducible, testable offline with 100% branch coverage, and independent of LLM model changes or
  free-tier provider fallbacks.
- **Safety gate on new schemes:** New schemes require human verification of drafted rules before
  moving from `data/rules/drafts/` to `data/rules/verified/`.
- **Question planning:** The LangGraph agent can compute exact information gain over missing
  fields in `unknown` schemes without extra LLM calls.
