"""Optional CPU cross-encoder reranker (BAAI/bge-reranker-v2-m3) and offline fake."""

import math
from collections.abc import Callable
from typing import TYPE_CHECKING, Protocol

if TYPE_CHECKING:
    from sentence_transformers import CrossEncoder


class Reranker(Protocol):
    """Protocol for query-passage relevance rerankers returning scores in [0, 1]."""

    def score(self, query: str, passages: list[str]) -> list[float]:
        """Score each passage for relevance to query."""
        ...


def _sigmoid(logit: float) -> float:
    if logit >= 0:
        return 1.0 / (1.0 + math.exp(-logit))
    exp_val = math.exp(logit)
    return exp_val / (1.0 + exp_val)


class BgeReranker:
    """Lazy-loading CPU CrossEncoder wrapper for BAAI/bge-reranker-v2-m3."""

    def __init__(self, model_name: str = "BAAI/bge-reranker-v2-m3") -> None:
        self.model_name = model_name
        self._model: CrossEncoder | None = None

    def _get_model(self) -> "CrossEncoder":
        if self._model is None:
            from sentence_transformers import CrossEncoder

            self._model = CrossEncoder(self.model_name, device="cpu")
        return self._model

    def score(self, query: str, passages: list[str]) -> list[float]:
        """Return sigmoid-normalized relevance scores in (0, 1) for passages."""
        if not passages:
            return []
        model = self._get_model()
        pairs = [(query, p) for p in passages]
        raw_scores = model.predict(pairs, show_progress_bar=False)  # type: ignore[arg-type]
        return [_sigmoid(float(val)) for val in raw_scores]


class FakeReranker:
    """Deterministic offline reranker for unit tests."""

    def __init__(self, scorer: Callable[[str, str], float] | None = None) -> None:
        self._scorer = scorer

    def score(self, query: str, passages: list[str]) -> list[float]:
        """Score passages using injected scorer or lexical overlap."""
        if self._scorer is not None:
            return [float(self._scorer(query, p)) for p in passages]
        q_words = set(query.lower().split())
        if not q_words:
            return [0.0 for _ in passages]
        scores: list[float] = []
        for p in passages:
            p_words = set(p.lower().split())
            overlap = len(q_words & p_words)
            scores.append(overlap / len(q_words))
        return scores
