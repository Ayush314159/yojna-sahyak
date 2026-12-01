"""Qdrant dense + BM25 sparse indexing pipeline for scheme chunks."""

import uuid
from pathlib import Path

from qdrant_client import QdrantClient
from qdrant_client.models import Distance, PayloadSchemaType, PointStruct, VectorParams

from agent.models import Chunk
from agent.retrieval.bm25 import BM25Index
from agent.retrieval.embeddings import Embedder
from pipelines.chunk.chunker import chunk_processed_dir, save_chunks_jsonl


def chunk_uuid(chunk_id: str) -> str:
    """Generate a deterministic UUIDv5 string from a chunk_id."""
    return str(uuid.uuid5(uuid.NAMESPACE_URL, chunk_id))


def ensure_collection(
    client: QdrantClient,
    collection_name: str,
    vector_size: int,
    *,
    recreate: bool = False,
    create_payload_indexes: bool = True,
) -> None:
    """Create the Qdrant collection and payload indexes if not present."""
    exists = client.collection_exists(collection_name)
    if exists and recreate:
        client.delete_collection(collection_name)
        exists = False

    if not exists:
        client.create_collection(
            collection_name=collection_name,
            vectors_config=VectorParams(size=vector_size, distance=Distance.COSINE),
        )
        if create_payload_indexes:
            for field_name in ("scheme_id", "state", "section", "lang"):
                client.create_payload_index(
                    collection_name=collection_name,
                    field_name=field_name,
                    field_schema=PayloadSchemaType.KEYWORD,
                )


def index_chunks(
    chunks: list[Chunk],
    qdrant_client: QdrantClient,
    collection_name: str,
    embedder: Embedder,
    *,
    bm25_out_path: Path | None = None,
    recreate: bool = False,
    create_payload_indexes: bool = True,
    batch_size: int = 32,
) -> BM25Index:
    """Embed and upsert chunks into Qdrant and build the BM25 sparse index."""
    ensure_collection(
        qdrant_client,
        collection_name,
        vector_size=embedder.dimension,
        recreate=recreate,
        create_payload_indexes=create_payload_indexes,
    )

    if chunks:
        vectors = embedder.embed_documents([c.text for c in chunks])
        for start in range(0, len(chunks), batch_size):
            batch_chunks = chunks[start : start + batch_size]
            batch_vecs = vectors[start : start + batch_size]
            points = [
                PointStruct(
                    id=chunk_uuid(chunk.chunk_id),
                    vector=vec,
                    payload=chunk.model_dump(mode="json"),
                )
                for chunk, vec in zip(batch_chunks, batch_vecs, strict=True)
            ]
            qdrant_client.upsert(collection_name=collection_name, points=points)

    bm25_index = BM25Index(chunks)
    if bm25_out_path is not None:
        bm25_index.save(bm25_out_path)
    return bm25_index


def run_index_pipeline(
    processed_dir: Path,
    chunks_out_path: Path,
    bm25_out_path: Path,
    qdrant_client: QdrantClient,
    collection_name: str,
    embedder: Embedder,
    *,
    recreate: bool = False,
    create_payload_indexes: bool = True,
) -> tuple[list[Chunk], BM25Index]:
    """Chunk processed schemes, save chunks JSONL, and index into Qdrant + BM25."""
    chunks = chunk_processed_dir(processed_dir)
    save_chunks_jsonl(chunks, chunks_out_path)
    bm25_index = index_chunks(
        chunks,
        qdrant_client,
        collection_name,
        embedder,
        bm25_out_path=bm25_out_path,
        recreate=recreate,
        create_payload_indexes=create_payload_indexes,
    )
    return chunks, bm25_index
