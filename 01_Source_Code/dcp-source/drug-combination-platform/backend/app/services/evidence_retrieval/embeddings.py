"""Pluggable embedding providers.

Two implementations behind one interface:

``LocalTfidfSvdEmbedder`` (default)
    TF-IDF over word and character n-grams, reduced by truncated SVD — classic
    latent semantic indexing. It is fitted on the corpus being indexed, needs
    no model download, runs anywhere, and is fully deterministic given a seed.
    Its semantic reach is weaker than a trained sentence encoder, which is
    stated in ``describe()`` and surfaced in the API rather than hidden.

``SentenceTransformerEmbedder``
    Wraps a sentence-transformers model when one is installed and reachable.
    Selected by setting ``EMBEDDING_PROVIDER=sentence_transformers``.

The default is the local provider because an embedding model that cannot be
downloaded in a restricted environment would otherwise take the whole
retrieval layer down with it.
"""

from __future__ import annotations

from abc import ABC, abstractmethod
from typing import Sequence

import numpy as np

from app.core.logging import get_logger

logger = get_logger(__name__)


class Embedder(ABC):
    name: str = "abstract"

    @abstractmethod
    def fit(self, corpus: Sequence[str]) -> "Embedder": ...

    @abstractmethod
    def encode(self, texts: Sequence[str]) -> np.ndarray: ...

    @property
    @abstractmethod
    def dimension(self) -> int: ...

    @abstractmethod
    def describe(self) -> dict: ...


def _l2_normalise(matrix: np.ndarray) -> np.ndarray:
    norms = np.linalg.norm(matrix, axis=1, keepdims=True)
    return matrix / np.where(norms == 0, 1.0, norms)


class LocalTfidfSvdEmbedder(Embedder):
    """Latent semantic embeddings fitted on the indexed corpus."""

    name = "local_tfidf_svd"

    def __init__(self, dimension: int = 256, *, seed: int = 42) -> None:
        self._requested_dimension = dimension
        self._seed = seed
        self._word = None
        self._char = None
        self._svd = None
        self._dimension = 0
        self._fitted = False

    def fit(self, corpus: Sequence[str]) -> "LocalTfidfSvdEmbedder":
        from sklearn.decomposition import TruncatedSVD
        from sklearn.feature_extraction.text import TfidfVectorizer

        texts = [t for t in corpus if t and t.strip()]
        if len(texts) < 2:
            logger.info("Embedder not fitted: corpus too small (%d documents).", len(texts))
            self._fitted = False
            return self

        self._word = TfidfVectorizer(
            lowercase=True,
            sublinear_tf=True,
            ngram_range=(1, 2),
            min_df=1,
            max_features=60_000,
            stop_words="english",
        )
        # Character n-grams make the representation robust to the morphological
        # variation typical of this domain (inhibitor/inhibition/inhibitory,
        # and gene-symbol spellings such as CYP3A4 vs CYP 3A4).
        self._char = TfidfVectorizer(
            analyzer="char_wb", ngram_range=(3, 5), min_df=1, max_features=60_000
        )
        from scipy.sparse import hstack

        matrix = hstack(
            [self._word.fit_transform(texts), self._char.fit_transform(texts)]
        ).tocsr()

        n_components = int(min(self._requested_dimension, max(2, min(matrix.shape) - 1)))
        self._svd = TruncatedSVD(n_components=n_components, random_state=self._seed)
        self._svd.fit(matrix)
        self._dimension = n_components
        self._fitted = True
        logger.info(
            "Fitted local embedder: %d documents, %d features, %d components.",
            len(texts),
            matrix.shape[1],
            n_components,
        )
        return self

    def encode(self, texts: Sequence[str]) -> np.ndarray:
        if not self._fitted:
            return np.zeros((len(texts), max(self._dimension, 1)), dtype=np.float32)
        from scipy.sparse import hstack

        safe = [t if t and t.strip() else " " for t in texts]
        matrix = hstack(
            [self._word.transform(safe), self._char.transform(safe)]  # type: ignore[union-attr]
        ).tocsr()
        return _l2_normalise(self._svd.transform(matrix).astype(np.float32))  # type: ignore[union-attr]

    @property
    def dimension(self) -> int:
        return self._dimension

    def describe(self) -> dict:
        return {
            "provider": self.name,
            "fitted": self._fitted,
            "dimension": self._dimension,
            "method": "TF-IDF (word 1-2 grams + char_wb 3-5 grams) reduced by truncated SVD",
            "requires_download": False,
            "deterministic": True,
            "limitation": (
                "Latent semantic indexing fitted on the retrieved corpus. It captures "
                "term co-occurrence rather than trained sentence semantics, so it is "
                "weaker than a neural sentence encoder at matching paraphrases that share "
                "no vocabulary. It is the default because it works without a model "
                "download; set EMBEDDING_PROVIDER=sentence_transformers to use a neural "
                "encoder where one is available."
            ),
        }


class SentenceTransformerEmbedder(Embedder):
    """Neural sentence embeddings, when the library and model are available."""

    name = "sentence_transformers"

    def __init__(self, model_name: str) -> None:
        self.model_name = model_name
        self._model = None
        self._error: str | None = None

    def fit(self, corpus: Sequence[str]) -> "SentenceTransformerEmbedder":
        try:
            from sentence_transformers import SentenceTransformer

            self._model = SentenceTransformer(self.model_name)
        except Exception as exc:  # not installed, or model not reachable
            self._error = f"{type(exc).__name__}: {exc}"
            logger.warning(
                "Sentence-transformer provider unavailable (%s); retrieval will report "
                "this and the caller should fall back.",
                self._error,
            )
        return self

    def encode(self, texts: Sequence[str]) -> np.ndarray:
        if self._model is None:
            return np.zeros((len(texts), 1), dtype=np.float32)
        vectors = self._model.encode(list(texts), normalize_embeddings=True)
        return np.asarray(vectors, dtype=np.float32)

    @property
    def dimension(self) -> int:
        if self._model is None:
            return 0
        return int(self._model.get_sentence_embedding_dimension())

    def describe(self) -> dict:
        return {
            "provider": self.name,
            "model": self.model_name,
            "fitted": self._model is not None,
            "dimension": self.dimension,
            "requires_download": True,
            "deterministic": True,
            "error": self._error,
        }


def build_embedder(provider: str, *, model_name: str, dimension: int) -> Embedder:
    if provider == "sentence_transformers":
        return SentenceTransformerEmbedder(model_name)
    return LocalTfidfSvdEmbedder(dimension=dimension)


__all__ = [
    "Embedder",
    "LocalTfidfSvdEmbedder",
    "SentenceTransformerEmbedder",
    "build_embedder",
]
