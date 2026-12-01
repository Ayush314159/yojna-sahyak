"""CLI entrypoint to chunk processed schemes and index into Qdrant + BM25."""

import argparse
from pathlib import Path

from qdrant_client import QdrantClient

from agent.api.settings import AgentSettings
from agent.retrieval.embeddings import BgeM3Embedder
from pipelines.index.indexer import run_index_pipeline


def main() -> None:
    """Chunk data/processed/*.json and build Qdrant + BM25 indexes."""
    settings = AgentSettings()
    parser = argparse.ArgumentParser(description="Chunk and index processed scheme documents.")
    parser.add_argument("--processed-dir", type=Path, default=Path("data/processed"))
    parser.add_argument("--chunks-out", type=Path, default=Path("data/cache/chunks.jsonl"))
    parser.add_argument("--bm25-out", type=Path, default=settings.bm25_index_path)
    parser.add_argument("--qdrant-url", type=str, default=settings.qdrant_url)
    parser.add_argument(
        "--qdrant-path",
        type=Path,
        default=settings.qdrant_path,
        help="Optional local embedded Qdrant path (used when Docker Qdrant is not running).",
    )
    parser.add_argument("--collection", type=str, default=settings.qdrant_collection)
    parser.add_argument("--recreate", action="store_true", help="Drop and recreate collection.")
    args = parser.parse_args()

    embedder = BgeM3Embedder(
        model_name=settings.embedding_model,
        cache_dir=settings.embedding_cache_dir,
    )
    use_local = args.qdrant_path is not None
    client = (
        QdrantClient(path=str(args.qdrant_path)) if use_local else QdrantClient(url=args.qdrant_url)
    )
    try:
        chunks, _ = run_index_pipeline(
            processed_dir=args.processed_dir,
            chunks_out_path=args.chunks_out,
            bm25_out_path=args.bm25_out,
            qdrant_client=client,
            collection_name=args.collection,
            embedder=embedder,
            recreate=args.recreate,
            create_payload_indexes=not use_local,
        )
    finally:
        client.close()

    target = f"path={args.qdrant_path}" if use_local else f"url={args.qdrant_url}"
    print(
        f"[INDEXED] {len(chunks)} chunks -> collection={args.collection} "
        f"({target}, bm25={args.bm25_out})"
    )


if __name__ == "__main__":
    main()
