import os
import uuid
from collections.abc import Callable, Sequence

from qdrant_client import QdrantClient
from qdrant_client.models import Distance, PointStruct, VectorParams

QDRANT_URL = os.environ.get("QDRANT_URL", "http://localhost:6333")
COLLECTION_NAME = "policy_docs"
EMBEDDING_DIM = 1536  # text-embedding-3-small

EmbedFn = Callable[[Sequence[str]], list[list[float]]]


def openai_embed(texts: Sequence[str]) -> list[list[float]]:
    from langchain_openai import OpenAIEmbeddings

    embedder = OpenAIEmbeddings(model="text-embedding-3-small")
    return embedder.embed_documents(list(texts))


class QdrantStore:
    """Thin wrapper around qdrant-client. The embedding function is injectable
    so tests can substitute a deterministic fake instead of calling OpenAI."""

    def __init__(
        self,
        client: QdrantClient | None = None,
        collection_name: str = COLLECTION_NAME,
        embed_fn: EmbedFn = openai_embed,
        vector_size: int = EMBEDDING_DIM,
    ):
        self.client = client or QdrantClient(url=QDRANT_URL)
        self.collection_name = collection_name
        self.embed_fn = embed_fn
        self.vector_size = vector_size

    def ensure_collection(self) -> None:
        if not self.client.collection_exists(self.collection_name):
            self.client.create_collection(
                collection_name=self.collection_name,
                vectors_config=VectorParams(
                    size=self.vector_size, distance=Distance.COSINE
                ),
            )

    def upsert_documents(self, chunks: Sequence[str], sources: Sequence[str]) -> None:
        self.ensure_collection()
        vectors = self.embed_fn(chunks)
        points = [
            PointStruct(
                id=str(uuid.uuid4()),
                vector=vector,
                payload={"text": chunk, "source": source},
            )
            for vector, chunk, source in zip(vectors, chunks, sources, strict=True)
        ]
        self.client.upsert(collection_name=self.collection_name, points=points)

    def search(self, query: str, top_k: int = 4) -> list[dict]:
        self.ensure_collection()
        query_vector = self.embed_fn([query])[0]
        results = self.client.query_points(
            collection_name=self.collection_name, query=query_vector, limit=top_k
        ).points
        return [
            {
                "text": r.payload["text"],
                "source": r.payload["source"],
                "score": r.score,
            }
            for r in results
        ]
