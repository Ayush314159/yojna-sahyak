"""Hybrid dense (Qdrant BGE-M3) + sparse (BM25) retriever with RRF and optional rerank."""

from typing import Literal

from pydantic import BaseModel, Field
from qdrant_client import QdrantClient
from qdrant_client.models import FieldCondition, Filter, MatchValue

from agent.models import Chunk
from agent.retrieval.bm25 import BM25Index, RetrievalFilters
from agent.retrieval.embeddings import Embedder
from agent.retrieval.reranker import Reranker


class RetrievedChunk(BaseModel):
    """A retrieved chunk with component ranks and final score."""

    chunk: Chunk
    score: float
    rrf_score: float
    dense_rank: int | None = None
    sparse_rank: int | None = None
    rerank_score: float | None = None


class RetrievalResult(BaseModel):
    """Result envelope returned by HybridRetriever."""

    status: Literal["ok", "no_answer"]
    query: str
    hits: list[RetrievedChunk] = Field(default_factory=list)
    max_score: float = 0.0
    message: str | None = None


def build_qdrant_filter(filters: RetrievalFilters | None) -> Filter | None:
    """Translate RetrievalFilters into a Qdrant Filter object."""
    if filters is None:
        return None
    must: list[FieldCondition] = []
    if filters.scheme_id is not None:
        must.append(FieldCondition(key="scheme_id", match=MatchValue(value=filters.scheme_id)))
    if filters.state is not None:
        must.append(FieldCondition(key="state", match=MatchValue(value=filters.state)))
    if filters.section is not None:
        must.append(FieldCondition(key="section", match=MatchValue(value=filters.section)))
    if filters.lang is not None:
        must.append(FieldCondition(key="lang", match=MatchValue(value=filters.lang)))
    if not must:
        return None
    return Filter(must=must)


class HybridRetriever:
    """Hybrid retriever combining Qdrant dense cosine + BM25 via Reciprocal Rank Fusion."""

    def __init__(
        self,
        qdrant_client: QdrantClient,
        collection_name: str,
        embedder: Embedder,
        bm25_index: BM25Index,
        *,
        reranker: Reranker | None = None,
        rrf_k: int = 60,
        min_score_threshold: float = 0.20,
        min_dense_score: float = 0.0,
    ) -> None:
        self._qdrant = qdrant_client
        self._collection = collection_name
        self._embedder = embedder
        self._bm25 = bm25_index
        self._reranker = reranker
        self._rrf_k = rrf_k
        self._min_score_threshold = min_score_threshold
        self._min_dense_score = min_dense_score

    def retrieve(
        self,
        query: str,
        filters: RetrievalFilters | None = None,
        *,
        k: int = 20,
        top_n: int = 5,
    ) -> RetrievalResult:
        """Retrieve top_n chunks using RRF over dense + sparse hits and optional reranker."""
        cleaned = query.strip()
        if not cleaned:
            return RetrievalResult(
                status="no_answer",
                query=query,
                hits=[],
                max_score=0.0,
                message="not found in official documents",
            )

        query_vec = self._embedder.embed_query(cleaned)
        qdrant_filter = build_qdrant_filter(filters)
        dense_resp = self._qdrant.query_points(
            collection_name=self._collection,
            query=query_vec,
            query_filter=qdrant_filter,
            limit=k,
            with_payload=True,
        )

        dense_ranks: dict[str, int] = {}
        chunks_by_id: dict[str, Chunk] = {}
        rank_counter = 0
        for point in dense_resp.points:
            if point.score is not None and float(point.score) < self._min_dense_score:
                continue
            if point.payload is None:
                continue
            chunk = Chunk.model_validate(point.payload)
            rank_counter += 1
            dense_ranks[chunk.chunk_id] = rank_counter
            chunks_by_id[chunk.chunk_id] = chunk

        sparse_hits = self._bm25.search(cleaned, filters=filters, k=k)
        sparse_ranks: dict[str, int] = {}
        for idx, (chunk, _bm25_score) in enumerate(sparse_hits, start=1):
            sparse_ranks[chunk.chunk_id] = idx
            chunks_by_id.setdefault(chunk.chunk_id, chunk)

        if not chunks_by_id:
            return RetrievalResult(
                status="no_answer",
                query=query,
                hits=[],
                max_score=0.0,
                message="not found in official documents",
            )

        max_possible_rrf = 2.0 / (self._rrf_k + 1)
        fused: list[RetrievedChunk] = []
        for chunk_id, chunk in chunks_by_id.items():
            d_rank = dense_ranks.get(chunk_id)
            s_rank = sparse_ranks.get(chunk_id)
            raw_rrf = 0.0
            if d_rank is not None:
                raw_rrf += 1.0 / (self._rrf_k + d_rank)
            if s_rank is not None:
                raw_rrf += 1.0 / (self._rrf_k + s_rank)
            norm_rrf = raw_rrf / max_possible_rrf
            fused.append(
                RetrievedChunk(
                    chunk=chunk,
                    score=norm_rrf,
                    rrf_score=raw_rrf,
                    dense_rank=d_rank,
                    sparse_rank=s_rank,
                )
            )

        fused.sort(key=lambda item: item.rrf_score, reverse=True)
        candidates = fused[:k]

        if self._reranker is not None and candidates:
            rerank_scores = self._reranker.score(
                cleaned, [item.chunk.text for item in candidates]
            )
            reranked: list[RetrievedChunk] = []
            for item, r_score in zip(candidates, rerank_scores, strict=True):
                reranked.append(
                    item.model_copy(update={"score": r_score, "rerank_score": r_score})
                )
            reranked.sort(key=lambda item: item.score, reverse=True)
            final_hits = reranked[:top_n]
        else:
            final_hits = candidates[:top_n]

        best_score = final_hits[0].score if final_hits else 0.0
        if not final_hits or best_score < self._min_score_threshold:
            return RetrievalResult(
                status="no_answer",
                query=query,
                hits=[],
                max_score=best_score,
                message="not found in official documents",
            )

        return RetrievalResult(
            status="ok",
            query=query,
            hits=final_hits,
            max_score=best_score,
        )
