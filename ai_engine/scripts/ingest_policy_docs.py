"""Chunks and embeds every markdown file in data/policy_docs/ into Qdrant.
Run once at deploy time (or whenever the policy docs change) — not on every
service startup, since re-embedding is unnecessary work and costs API calls.

Usage: python -m ai_engine.scripts.ingest_policy_docs
"""

import glob
import os

from ai_engine.retrieval.qdrant_store import QdrantStore

DATA_DIR = os.environ.get(
    "POLICY_DOCS_DIR",
    os.path.join(os.path.dirname(__file__), "..", "..", "data", "policy_docs"),
)
CHUNK_SIZE = 800


def _chunk_text(text: str, chunk_size: int = CHUNK_SIZE) -> list[str]:
    paragraphs = [p.strip() for p in text.split("\n\n") if p.strip()]
    chunks: list[str] = []
    current = ""
    for paragraph in paragraphs:
        if current and len(current) + len(paragraph) + 2 > chunk_size:
            chunks.append(current)
            current = paragraph
        else:
            current = f"{current}\n\n{paragraph}" if current else paragraph
    if current:
        chunks.append(current)
    return chunks


def main() -> None:
    store = QdrantStore()
    all_chunks: list[str] = []
    all_sources: list[str] = []

    for path in sorted(glob.glob(os.path.join(DATA_DIR, "*.md"))):
        source = os.path.basename(path)
        with open(path, encoding="utf-8") as f:
            text = f.read()
        for chunk in _chunk_text(text):
            all_chunks.append(chunk)
            all_sources.append(source)

    if not all_chunks:
        raise SystemExit(f"No .md files found in {DATA_DIR}")

    store.upsert_documents(all_chunks, all_sources)
    print(f"Ingested {len(all_chunks)} chunks from {len(set(all_sources))} documents.")


if __name__ == "__main__":
    main()
