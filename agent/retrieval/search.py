"""CLI to test hybrid retrieval against Qdrant + BM25 + optional BGE reranker."""

import argparse
from pathlib import Path

from qdrant_client import QdrantClient

from agent.api.settings import AgentSettings
from agent.models import SectionName
from agent.retrieval.bm25 import BM25Index, RetrievalFilters
from agent.retrieval.embeddings import BgeM3Embedder
from agent.retrieval.reranker import BgeReranker
from agent.retrieval.retriever import HybridRetriever


def main() -> None:
    """Run a hybrid retrieval query and print top ranked chunks."""
    settings = AgentSettings()
    parser = argparse.ArgumentParser(description="Search indexed government scheme chunks.")
    parser.add_argument("query", type=str, help="Natural language search query")
    parser.add_argument("--scheme", type=str, default=None, help="Filter by scheme_id")
    parser.add_argument("--state", type=str, default=None, help="Filter by state")
    parser.add_argument("--section", type=str, default=None, help="Filter by section name")
    parser.add_argument("--lang", type=str, default=None, help="Filter by language code")
    parser.add_argument("--top", type=int, default=5, help="Number of results to show")
    parser.add_argument("--k", type=int, default=20, help="Candidate pool before rerank")
    parser.add_argument("--no-rerank", action="store_true", help="Disable cross-encoder reranker")
    parser.add_argument("--qdrant-url", type=str, default=settings.qdrant_url)
    parser.add_argument("--qdrant-path", type=Path, default=settings.qdrant_path)
    parser.add_argument("--threshold", type=float, default=settings.min_retrieval_score)
    parser.add_argument("--min-dense-score", type=float, default=settings.min_dense_score)
    args = parser.parse_args()

    section_filter: SectionName | None = args.section
    filters = RetrievalFilters(
        scheme_id=args.scheme,
        state=args.state,
        section=section_filter,
        lang=args.lang,
    )
    filters_arg: RetrievalFilters | None = (
        filters
        if any([filters.scheme_id, filters.state, filters.section, filters.lang])
        else None
    )

    embedder = BgeM3Embedder(
        model_name=settings.embedding_model,
        cache_dir=settings.embedding_cache_dir,
    )
    bm25_index = BM25Index.load(settings.bm25_index_path)
    reranker = (
        None
        if (args.no_rerank or not settings.enable_reranker)
        else BgeReranker(model_name=settings.reranker_model)
    )
    client = (
        QdrantClient(path=str(args.qdrant_path))
        if args.qdrant_path is not None
        else QdrantClient(url=args.qdrant_url)
    )
    try:
        retriever = HybridRetriever(
            qdrant_client=client,
            collection_name=settings.qdrant_collection,
            embedder=embedder,
            bm25_index=bm25_index,
            reranker=reranker,
            min_score_threshold=args.threshold,
            min_dense_score=args.min_dense_score,
        )
        result = retriever.retrieve(args.query, filters=filters_arg, k=args.k, top_n=args.top)
    finally:
        client.close()

    if result.status == "no_answer":
        print(f"[NO_ANSWER] max_score={result.max_score:.4f} — {result.message}")
        return

    for idx, hit in enumerate(result.hits, start=1):
        snippet = hit.chunk.text.replace("\n", " ")[:180]
        print(
            f"{idx}. [{hit.chunk.chunk_id}] score={hit.score:.4f} "
            f"(dense={hit.dense_rank}, bm25={hit.sparse_rank}) "
            f"url={hit.chunk.source_url}\n   {snippet}..."
        )


if __name__ == "__main__":
    main()
