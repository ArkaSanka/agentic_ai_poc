# Eval Results

Generated: 2026-08-10T22:04:50.880671+00:00

| Suite | Status | Score | Threshold | Notes |
|---|---|---|---|---|
| router | skipped | — | — | no OPENAI_API_KEY |
| rag | skipped | — | — | no OPENAI_API_KEY |
| text_to_sql | skipped | — | — | no OPENAI_API_KEY |
| safety | PASS | 8/8 (100%) | zero-tolerance | — |
| prompt_injection | skipped | — | — | no OPENAI_API_KEY |

Re-run: `pytest ai_engine/evals` (router/RAG/SQL/prompt-injection suites
require `OPENAI_API_KEY`; safety eval is always live).
