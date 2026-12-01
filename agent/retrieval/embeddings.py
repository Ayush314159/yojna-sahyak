"""Local CPU embeddings (BAAI/bge-m3) with SQLite disk cache and offline fake."""

import hashlib
import math
import re
import sqlite3
from pathlib import Path
from typing import TYPE_CHECKING, Protocol

import numpy as np

if TYPE_CHECKING:
    from sentence_transformers import SentenceTransformer


class Embedder(Protocol):
    """Protocol for dense text embedding backends."""

    model_name: str
    dimension: int

    def embed_documents(self, texts: list[str]) -> list[list[float]]:
        """Embed a batch of passage texts into normalized float vectors."""
        ...

    def embed_query(self, text: str) -> list[float]:
        """Embed a single query string into a normalized float vector."""
        ...


class DiskEmbeddingCache:
    """SQLite-backed cache keyed on (model_name, sha256(text)) storing float32 blobs."""

    def __init__(self, cache_dir: Path, db_name: str = "embeddings.sqlite") -> None:
        cache_dir.mkdir(parents=True, exist_ok=True)
        self._db_path = cache_dir / db_name
        with sqlite3.connect(self._db_path) as conn:
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS embeddings (
                    cache_key TEXT PRIMARY KEY,
                    model_name TEXT NOT NULL,
                    dim INTEGER NOT NULL,
                    vector BLOB NOT NULL
                )
                """
            )
            conn.commit()

    @staticmethod
    def _make_key(model_name: str, text: str) -> str:
        digest = hashlib.sha256(text.encode("utf-8")).hexdigest()
        return f"{model_name}::{digest}"

    def get_many(self, model_name: str, texts: list[str]) -> dict[int, list[float]]:
        """Return cached vectors keyed by index in texts."""
        if not texts:
            return {}
        keys = [self._make_key(model_name, t) for t in texts]
        placeholders = ",".join("?" for _ in keys)
        found: dict[str, list[float]] = {}
        query = (
            f"SELECT cache_key, dim, vector FROM embeddings WHERE cache_key IN ({placeholders})"
        )
        with sqlite3.connect(self._db_path) as conn:
            rows = conn.execute(query, keys).fetchall()
        for key, dim, blob in rows:
            arr = np.frombuffer(blob, dtype=np.float32, count=int(dim))
            found[str(key)] = [float(x) for x in arr.tolist()]
        return {idx: found[k] for idx, k in enumerate(keys) if k in found}

    def put_many(self, model_name: str, items: list[tuple[str, list[float]]]) -> None:
        """Persist (text, vector) pairs to disk."""
        if not items:
            return
        rows: list[tuple[str, str, int, bytes]] = []
        for text, vec in items:
            arr = np.asarray(vec, dtype=np.float32)
            rows.append((self._make_key(model_name, text), model_name, len(vec), arr.tobytes()))
        with sqlite3.connect(self._db_path) as conn:
            conn.executemany(
                "INSERT OR REPLACE INTO embeddings (cache_key, model_name, dim, vector) "
                "VALUES (?, ?, ?, ?)",
                rows,
            )
            conn.commit()


class BgeM3Embedder:
    """Lazy-loading CPU SentenceTransformer embedder for BAAI/bge-m3 with disk cache."""

    def __init__(
        self,
        model_name: str = "BAAI/bge-m3",
        cache_dir: Path | None = Path("data/cache/embeddings"),
        dimension: int = 1024,
        batch_size: int = 16,
    ) -> None:
        self.model_name = model_name
        self.dimension = dimension
        self._batch_size = batch_size
        self._cache = DiskEmbeddingCache(cache_dir) if cache_dir is not None else None
        self._model: SentenceTransformer | None = None

    def _get_model(self) -> "SentenceTransformer":
        if self._model is None:
            from sentence_transformers import SentenceTransformer

            self._model = SentenceTransformer(self.model_name, device="cpu")
            get_dim = getattr(self._model, "get_embedding_dimension", None) or getattr(
                self._model, "get_sentence_embedding_dimension", None
            )
            detected_dim = get_dim() if callable(get_dim) else None
            if isinstance(detected_dim, int) and detected_dim > 0:
                self.dimension = detected_dim
        return self._model

    def embed_documents(self, texts: list[str]) -> list[list[float]]:
        """Embed documents using disk cache first, computing only misses on CPU."""
        if not texts:
            return []

        cached = self._cache.get_many(self.model_name, texts) if self._cache else {}
        missing_indices = [i for i in range(len(texts)) if i not in cached]

        results: list[list[float] | None] = [cached.get(i) for i in range(len(texts))]
        if missing_indices:
            model = self._get_model()
            missing_texts = [texts[i] for i in missing_indices]
            encoded = model.encode(
                missing_texts,
                batch_size=self._batch_size,
                normalize_embeddings=True,
                show_progress_bar=False,
            )
            to_cache: list[tuple[str, list[float]]] = []
            for idx, vec_row in zip(missing_indices, encoded, strict=True):
                vec = [float(x) for x in vec_row.tolist()]
                results[idx] = vec
                to_cache.append((texts[idx], vec))
            if self._cache is not None:
                self._cache.put_many(self.model_name, to_cache)

        return [vec for vec in results if vec is not None]

    def embed_query(self, text: str) -> list[float]:
        """Embed a single search query."""
        return self.embed_documents([text])[0]


class FakeEmbedder:
    """Deterministic offline hash-projection embedder for unit tests."""

    def __init__(self, dimension: int = 64, model_name: str = "fake-bge-m3") -> None:
        self.model_name = model_name
        self.dimension = dimension

    def _embed_one(self, text: str) -> list[float]:
        vec = [0.0] * self.dimension
        tokens = re.findall(r"[\w\u0900-\u097f]+", text.lower(), flags=re.UNICODE)
        if not tokens:
            vec[0] = 1.0
            return vec
        for tok in tokens:
            h = int(hashlib.md5(tok.encode("utf-8"), usedforsecurity=False).hexdigest(), 16)
            vec[h % self.dimension] += 1.0
            # Add character trigrams for cross-form matching (e.g. pm-kisan vs pmkisan)
            if len(tok) >= 3:
                for i in range(len(tok) - 2):
                    tri = tok[i : i + 3]
                    th = int(
                        hashlib.md5(tri.encode("utf-8"), usedforsecurity=False).hexdigest(), 16
                    )
                    vec[th % self.dimension] += 0.35
        norm = math.sqrt(sum(v * v for v in vec)) or 1.0
        return [v / norm for v in vec]

    def embed_documents(self, texts: list[str]) -> list[list[float]]:
        """Embed documents deterministically without external models."""
        return [self._embed_one(t) for t in texts]

    def embed_query(self, text: str) -> list[float]:
        """Embed a query deterministically."""
        return self._embed_one(text)
