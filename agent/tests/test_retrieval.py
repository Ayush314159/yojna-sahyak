"""Offline unit tests for disk embedding cache, BM25, Qdrant indexing, and HybridRetriever."""

from pathlib import Path

from qdrant_client import QdrantClient

from agent.models import Chunk
from agent.retrieval.bm25 import BM25Index, RetrievalFilters
from agent.retrieval.embeddings import DiskEmbeddingCache, FakeEmbedder
from agent.retrieval.reranker import FakeReranker
from agent.retrieval.retriever import HybridRetriever
from pipelines.index.indexer import index_chunks


def _fixture_chunks() -> list[Chunk]:
    return [
        Chunk(
            chunk_id="pm-kisan#eligibility-0",
            scheme_id="pm-kisan",
            section="eligibility",
            source_url="https://www.myscheme.gov.in/schemes/pm-kisan",
            state=None,
            lang="en",
            text=(
                "Pradhan Mantri Kisan Samman Nidhi (PM-KISAN) — Eligibility\n"
                "All landholding farmer families owning cultivable land are eligible for Rs 6000."
            ),
            token_count=20,
        ),
        Chunk(
            chunk_id="pm-kisan#exclusions-0",
            scheme_id="pm-kisan",
            section="exclusions",
            source_url="https://www.myscheme.gov.in/schemes/pm-kisan",
            state=None,
            lang="en",
            text=(
                "Pradhan Mantri Kisan Samman Nidhi (PM-KISAN) — Exclusions\n"
                "Income tax payers, doctors, engineers, and institutional landholders are excluded."
            ),
            token_count=18,
        ),
        Chunk(
            chunk_id="pmuy#eligibility-0",
            scheme_id="pmuy",
            section="eligibility",
            source_url="https://www.myscheme.gov.in/schemes/pmuy",
            state=None,
            lang="en",
            text=(
                "Pradhan Mantri Ujjwala Yojana (PMUY) — Eligibility\n"
                "Adult woman belonging to a poor household without an LPG gas connection."
            ),
            token_count=18,
        ),
        Chunk(
            chunk_id="jmmsy#eligibility-0",
            scheme_id="jmmsy",
            section="eligibility",
            source_url="https://www.myscheme.gov.in/schemes/jmmsy",
            state="Jharkhand",
            lang="en",
            text=(
                "Jharkhand Mukhyamantri Maiya Samman Yojana — Eligibility\n"
                "Female permanent resident of Jharkhand aged between 21 and 49 years."
            ),
            token_count=18,
        ),
        Chunk(
            chunk_id="jmmsy#eligibility-1",
            scheme_id="jmmsy",
            section="eligibility",
            source_url="https://www.myscheme.gov.in/hi/schemes/jmmsy",
            state="Jharkhand",
            lang="hi",
            text="झारखंड मुख्यमंत्री मंईयां सम्मान योजना पात्रता: 21 से 49 वर्ष की महिला निवासी।",
            token_count=16,
        ),
    ]


def test_disk_embedding_cache_roundtrip(tmp_path: Path) -> None:
    cache = DiskEmbeddingCache(tmp_path / "emb_cache")
    cache.put_many("BAAI/bge-m3", [("hello", [0.1, 0.2, 0.3])])
    hits = cache.get_many("BAAI/bge-m3", ["hello", "missing"])
    assert 0 in hits
    assert 1 not in hits
    assert len(hits[0]) == 3
    assert abs(hits[0][0] - 0.1) < 1e-5


def test_hybrid_retriever_filters_rrf_rerank_and_threshold(tmp_path: Path) -> None:
    chunks = _fixture_chunks()
    client = QdrantClient(":memory:")
    embedder = FakeEmbedder(dimension=64)
    index_chunks(
        chunks,
        client,
        "test_schemes",
        embedder,
        bm25_out_path=tmp_path / "bm25.json",
        create_payload_indexes=False,
    )
    reloaded_bm25 = BM25Index.load(tmp_path / "bm25.json")
    assert len(reloaded_bm25.chunks) == len(chunks)

    # 1. RRF without reranker ranks PM-KISAN eligibility top for PM Kisan query
    retriever_no_rerank = HybridRetriever(
        qdrant_client=client,
        collection_name="test_schemes",
        embedder=embedder,
        bm25_index=reloaded_bm25,
        reranker=None,
        min_score_threshold=0.20,
    )
    res = retriever_no_rerank.retrieve("PM Kisan cultivable land eligible", k=20, top_n=5)
    assert res.status == "ok"
    assert res.hits[0].chunk.chunk_id == "pm-kisan#eligibility-0"
    assert res.hits[0].dense_rank is not None
    assert res.hits[0].sparse_rank is not None
    assert res.hits[0].rerank_score is None

    # 2. Metadata filters restrict both dense and sparse hits
    filtered = retriever_no_rerank.retrieve(
        "eligible",
        filters=RetrievalFilters(state="Jharkhand", lang="hi"),
        k=20,
        top_n=5,
    )
    assert filtered.status == "ok"
    assert [h.chunk.chunk_id for h in filtered.hits] == ["jmmsy#eligibility-1"]

    section_filtered = retriever_no_rerank.retrieve(
        "PM Kisan",
        filters=RetrievalFilters(scheme_id="pm-kisan", section="exclusions"),
    )
    assert section_filtered.status == "ok"
    assert [h.chunk.chunk_id for h in section_filtered.hits] == ["pm-kisan#exclusions-0"]

    # 3. Reranker orders candidates using rerank scores
    retriever_rerank = HybridRetriever(
        qdrant_client=client,
        collection_name="test_schemes",
        embedder=embedder,
        bm25_index=reloaded_bm25,
        reranker=FakeReranker(),
        min_score_threshold=0.20,
    )
    reranked = retriever_rerank.retrieve("adult woman poor household LPG gas", k=20, top_n=3)
    assert reranked.status == "ok"
    assert reranked.hits[0].chunk.chunk_id == "pmuy#eligibility-0"
    assert reranked.hits[0].rerank_score is not None

    # 4. Out-of-domain query below threshold returns no_answer
    no_hit = retriever_rerank.retrieve("quantum mechanics chocolate cake recipe")
    assert no_hit.status == "no_answer"
    assert no_hit.hits == []
    assert no_hit.message == "not found in official documents"
