"""Multilingual sparse BM25 index with payload filtering and JSON persistence."""

import json
import re
from pathlib import Path

from pydantic import BaseModel
from rank_bm25 import BM25Okapi

from agent.models import Chunk, SectionName


class RetrievalFilters(BaseModel):
    """Optional metadata filters shared across dense Qdrant and sparse BM25."""

    scheme_id: str | None = None
    state: str | None = None
    section: SectionName | None = None
    lang: str | None = None


def tokenize_multilingual(text: str) -> list[str]:
    """Tokenize English, Hinglish, and Devanagari Hindi text for BM25."""
    lowered = text.lower()
    base_tokens = re.findall(r"[\w\u0900-\u097f]+", lowered, flags=re.UNICODE)
    # Also emit joined compound forms like "pm-kisan" -> "pmkisan"
    compound_tokens = [
        re.sub(r"[-_]", "", part)
        for part in re.findall(r"[\w\u0900-\u097f]+(?:-[\w\u0900-\u097f]+)+", lowered)
    ]
    return base_tokens + [tok for tok in compound_tokens if tok not in base_tokens]


def matches_filters(chunk: Chunk, filters: RetrievalFilters | None) -> bool:
    """Return True if chunk satisfies every non-None field in filters."""
    if filters is None:
        return True
    if filters.scheme_id is not None and chunk.scheme_id != filters.scheme_id:
        return False
    if filters.section is not None and chunk.section != filters.section:
        return False
    if filters.lang is not None and chunk.lang != filters.lang:
        return False
    if filters.state is not None:
        if chunk.state is None:
            return False
        if chunk.state.strip().lower() != filters.state.strip().lower():
            return False
    return True


class BM25Index:
    """In-memory and JSON-serializable BM25Okapi index over scheme chunks."""

    def __init__(self, chunks: list[Chunk]) -> None:
        self.chunks = list(chunks)
        self._tokenized = [tokenize_multilingual(c.text) for c in self.chunks]
        self._bm25: BM25Okapi | None = (
            BM25Okapi(self._tokenized) if self._tokenized else None
        )

    def search(
        self,
        query: str,
        *,
        filters: RetrievalFilters | None = None,
        k: int = 20,
    ) -> list[tuple[Chunk, float]]:
        """Return up to k matching chunks with strictly positive BM25 scores."""
        if self._bm25 is None or not self.chunks:
            return []
        q_tokens = tokenize_multilingual(query)
        if not q_tokens:
            return []

        scores = self._bm25.get_scores(q_tokens)
        scored: list[tuple[Chunk, float]] = []
        for idx, chunk in enumerate(self.chunks):
            if not matches_filters(chunk, filters):
                continue
            score = float(scores[idx])
            if score > 0.0:
                scored.append((chunk, score))

        scored.sort(key=lambda item: item[1], reverse=True)
        return scored[:k]

    def save(self, path: Path) -> Path:
        """Persist chunks to JSON so BM25 can be rebuilt cleanly without pickle."""
        path.parent.mkdir(parents=True, exist_ok=True)
        payload = {"chunks": [c.model_dump(mode="json") for c in self.chunks]}
        path.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
        return path

    @classmethod
    def load(cls, path: Path) -> "BM25Index":
        """Load persisted chunks JSON and initialize BM25Okapi."""
        if not path.exists():
            return cls([])
        raw = json.loads(path.read_text(encoding="utf-8"))
        chunks = [Chunk.model_validate(item) for item in raw.get("chunks", [])]
        return cls(chunks)
