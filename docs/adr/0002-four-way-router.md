# ADR 0002: Four-way intent router, `web_search` as a top-level intent

## Status
Accepted

## Context
The PRD specified a three-way router (`rag_documents`, `text_to_sql`, `simplebank_service`). Adding an Exa-backed web-search skill for generic banking questions (current interest rates, general financial advice) raised the question of whether `web_search` should be a fourth top-level router intent, or a tool the RAG node calls conditionally when its own retrieval comes up empty.

## Decision
`web_search` is a fourth top-level intent, classified by the same router alongside the other three. The RAG node stays strictly grounded in the internal policy corpus — it never blends in general LLM knowledge or web content, and explicitly declines ("not covered in our policy documents") on an out-of-corpus question rather than falling back to a web search or guessing.

## Consequences
- The two intents stay cleanly separated: `rag_documents` answers are always traceable to a specific internal document; `web_search` answers are always traceable to an external URL. Mixing them would make "where did this answer come from" ambiguous, which matters for a banking assistant.
- The eval suite includes an explicit grounding case (`ai_engine/evals/golden/rag_qna.yaml`, the Mars-colonies case) asserting the RAG node declines rather than fabricates — this is what actually enforces the separation, not just the prompt wording.
- The router now has 4 branches to classify correctly instead of 3, a slightly larger classification surface — mitigated by the router eval's accuracy threshold (`ai_engine/evals/test_router_eval.py`, ≥90%).
