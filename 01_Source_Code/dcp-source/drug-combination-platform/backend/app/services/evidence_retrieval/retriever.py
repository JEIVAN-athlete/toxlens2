"""Hybrid evidence retrieval.

Pipeline, matching the eleven steps the brief asks for:

1. **Query planning** — the pair generates a set of targeted queries rather
   than one, because PK, PD, toxicity and formulation evidence live under
   different vocabulary.
2. **Retrieve** from Europe PMC (and a caller-supplied corpus in tests).
3. **Clean** — whitespace and markup normalisation.
4. **Chunk** — title and abstract split into overlapping passages, so a long
   abstract does not dilute a relevant sentence.
5. **Embed** with the configured provider.
6. **Index** both a BM25 lexical index and a dense vector index.
7. **Lexical search** (BM25) and 8. **semantic search** (cosine).
9. **Fuse** with reciprocal rank fusion.
10. **Rerank** with a feature-based scorer that rewards *combination* relevance
    — a record naming both ingredients outranks one naming either.
11. **Hand the graded evidence to the analysis modules**.

The vector store is embedded by default. If ``QDRANT_URL`` is configured the
same interface is backed by Qdrant; the API reports which backend is live.

BM25 is implemented here rather than pulled in as a dependency, because the
scoring needs to be inspectable for the test suite to assert on it.
"""

from __future__ import annotations

import math
import re
from collections import Counter
from dataclasses import dataclass, field
from typing import Iterable, Sequence

import numpy as np

from app.core.config import get_settings
from app.core.errors import SourceStatus
from app.core.evidence import EvidenceItem
from app.core.logging import get_logger
from app.services.evidence_retrieval.embeddings import Embedder, build_embedder
from app.services.evidence_retrieval.sources import EuropePmcClient, LiteratureRecord

logger = get_logger(__name__)

_TOKEN = re.compile(r"[a-z0-9][a-z0-9\-]*")
_WS = re.compile(r"\s+")


def clean_text(text: str) -> str:
    text = re.sub(r"<[^>]+>", " ", text or "")
    return _WS.sub(" ", text).strip()


def tokenize(text: str) -> list[str]:
    return _TOKEN.findall((text or "").lower())


# ---------------------------------------------------------------------------
# Chunking
# ---------------------------------------------------------------------------


@dataclass
class Chunk:
    id: str
    record_index: int
    text: str
    section: str  # "title" | "abstract"
    position: int


def chunk_record(record: LiteratureRecord, index: int, *, words: int = 90, overlap: int = 25) -> list[Chunk]:
    chunks = [
        Chunk(id=f"{index}:t0", record_index=index, text=clean_text(record.title), section="title", position=0)
    ]
    abstract = clean_text(record.abstract or "")
    if abstract:
        tokens = abstract.split()
        step = max(1, words - overlap)
        for pos, start in enumerate(range(0, len(tokens), step)):
            piece = " ".join(tokens[start : start + words])
            if not piece.strip():
                continue
            chunks.append(
                Chunk(id=f"{index}:a{pos}", record_index=index, text=piece, section="abstract", position=pos)
            )
            if start + words >= len(tokens):
                break
    return chunks


# ---------------------------------------------------------------------------
# BM25
# ---------------------------------------------------------------------------


class Bm25Index:
    """Okapi BM25. Implemented inline so its scoring is testable."""

    def __init__(self, k1: float = 1.5, b: float = 0.75) -> None:
        self.k1, self.b = k1, b
        self._docs: list[list[str]] = []
        self._tf: list[Counter] = []
        self._df: Counter = Counter()
        self._avg_len = 0.0

    def fit(self, texts: Sequence[str]) -> "Bm25Index":
        self._docs = [tokenize(t) for t in texts]
        self._tf = [Counter(d) for d in self._docs]
        self._df = Counter()
        for tf in self._tf:
            self._df.update(tf.keys())
        self._avg_len = (sum(len(d) for d in self._docs) / len(self._docs)) if self._docs else 0.0
        return self

    def _idf(self, term: str) -> float:
        n = len(self._docs)
        df = self._df.get(term, 0)
        # Standard BM25 idf with the +1 that keeps it non-negative.
        return math.log(1 + (n - df + 0.5) / (df + 0.5))

    def search(self, query: str, top_k: int = 50) -> list[tuple[int, float]]:
        if not self._docs:
            return []
        terms = tokenize(query)
        scores = np.zeros(len(self._docs), dtype=np.float32)
        for term in terms:
            if term not in self._df:
                continue
            idf = self._idf(term)
            for i, tf in enumerate(self._tf):
                freq = tf.get(term, 0)
                if not freq:
                    continue
                length = len(self._docs[i]) or 1
                denom = freq + self.k1 * (1 - self.b + self.b * length / (self._avg_len or 1))
                scores[i] += idf * (freq * (self.k1 + 1)) / denom
        order = np.argsort(-scores)[:top_k]
        return [(int(i), float(scores[i])) for i in order if scores[i] > 0]


# ---------------------------------------------------------------------------
# Vector store
# ---------------------------------------------------------------------------


class EmbeddedVectorStore:
    """In-process cosine-similarity store. Default vector backend."""

    backend = "embedded"

    def __init__(self) -> None:
        self._matrix: np.ndarray | None = None

    def upsert(self, vectors: np.ndarray) -> None:
        self._matrix = vectors

    def search(self, query: np.ndarray, top_k: int = 50) -> list[tuple[int, float]]:
        if self._matrix is None or self._matrix.size == 0 or query.size == 0:
            return []
        sims = self._matrix @ query.ravel()
        order = np.argsort(-sims)[:top_k]
        return [(int(i), float(sims[i])) for i in order if sims[i] > 0]


class QdrantVectorStore(EmbeddedVectorStore):
    """Qdrant-backed store, used when QDRANT_URL is configured.

    Falls back to the embedded implementation and records why if the client is
    unavailable, so a misconfigured vector database degrades retrieval quality
    instead of taking the analysis down.
    """

    backend = "qdrant"

    def __init__(self, url: str, api_key: str | None, collection: str) -> None:
        super().__init__()
        self.collection = collection
        self._client = None
        self.error: str | None = None
        try:
            from qdrant_client import QdrantClient

            self._client = QdrantClient(url=url, api_key=api_key)
        except Exception as exc:
            self.error = f"{type(exc).__name__}: {exc}"
            self.backend = "embedded_fallback"
            logger.warning("Qdrant unavailable (%s); using embedded vector store.", self.error)

    def upsert(self, vectors: np.ndarray) -> None:
        super().upsert(vectors)
        if self._client is None:
            return
        try:
            from qdrant_client.models import Distance, PointStruct, VectorParams

            self._client.recreate_collection(
                collection_name=self.collection,
                vectors_config=VectorParams(size=vectors.shape[1], distance=Distance.COSINE),
            )
            self._client.upsert(
                collection_name=self.collection,
                points=[
                    PointStruct(id=i, vector=v.tolist(), payload={"chunk_index": i})
                    for i, v in enumerate(vectors)
                ],
            )
        except Exception as exc:
            self.error = f"upsert failed: {type(exc).__name__}: {exc}"
            self.backend = "embedded_fallback"
            logger.warning("Qdrant upsert failed (%s); using embedded vector store.", self.error)

    def search(self, query: np.ndarray, top_k: int = 50) -> list[tuple[int, float]]:
        if self._client is None or self.backend == "embedded_fallback":
            return super().search(query, top_k)
        try:
            hits = self._client.search(
                collection_name=self.collection, query_vector=query.ravel().tolist(), limit=top_k
            )
            return [(int(h.payload["chunk_index"]), float(h.score)) for h in hits]
        except Exception as exc:
            self.error = f"search failed: {type(exc).__name__}: {exc}"
            logger.warning("Qdrant search failed (%s); using embedded vector store.", self.error)
            return super().search(query, top_k)


# ---------------------------------------------------------------------------
# Query planning
# ---------------------------------------------------------------------------


def plan_queries(name_a: str, name_b: str, *, therapeutic_area: str | None = None) -> list[dict[str, str]]:
    """Targeted queries per evidence domain.

    One combined query would under-retrieve: the vocabulary of a PK interaction
    study has little overlap with that of a tablet compatibility study.
    """
    pair = f'"{name_a}" AND "{name_b}"'
    queries = [
        {"intent": "combination", "query": pair, "tags": "combination"},
        {"intent": "pk_interaction", "query": f"{pair} AND (pharmacokinetic OR interaction OR exposure OR AUC)", "tags": "combination,pk"},
        {"intent": "pd_interaction", "query": f"{pair} AND (synergy OR synergistic OR additive OR antagonism OR combination index)", "tags": "combination,pd"},
        {"intent": "combination_safety", "query": f"{pair} AND (toxicity OR adverse OR safety OR risk)", "tags": "combination,toxicity"},
        {"intent": "formulation", "query": f"{pair} AND (compatibility OR stability OR \"fixed-dose combination\" OR formulation)", "tags": "combination,formulation"},
        {"intent": "single_a_safety", "query": f'"{name_a}" AND (toxicity OR hepatotoxicity OR adverse effects)', "tags": "individual"},
        {"intent": "single_b_safety", "query": f'"{name_b}" AND (toxicity OR hepatotoxicity OR adverse effects)', "tags": "individual"},
        {"intent": "single_a_metabolism", "query": f'"{name_a}" AND (cytochrome P450 OR CYP OR transporter OR metabolism)', "tags": "individual,pk"},
        {"intent": "single_b_metabolism", "query": f'"{name_b}" AND (cytochrome P450 OR CYP OR transporter OR metabolism)', "tags": "individual,pk"},
    ]
    if therapeutic_area:
        queries.append(
            {
                "intent": "therapeutic_area",
                "query": f'{pair} AND "{therapeutic_area}"',
                "tags": "combination,therapeutic",
            }
        )
    return queries


# ---------------------------------------------------------------------------
# Retrieval result
# ---------------------------------------------------------------------------


@dataclass
class RetrievalResult:
    evidence: list[EvidenceItem] = field(default_factory=list)
    records: list[LiteratureRecord] = field(default_factory=list)
    queries_run: list[dict] = field(default_factory=list)
    source_statuses: list[SourceStatus] = field(default_factory=list)
    index_stats: dict = field(default_factory=dict)
    notes: list[str] = field(default_factory=list)

    @property
    def combination_evidence(self) -> list[EvidenceItem]:
        return [e for e in self.evidence if e.is_about_combination]


class EvidenceRetriever:
    """Orchestrates retrieval, indexing, hybrid search and reranking."""

    def __init__(
        self,
        *,
        europepmc: EuropePmcClient | None = None,
        embedder: Embedder | None = None,
    ) -> None:
        settings = get_settings()
        self.settings = settings
        self._pmc = europepmc
        self._embedder = embedder or build_embedder(
            settings.embedding_provider,
            model_name=settings.embedding_model_name,
            dimension=settings.embedding_dimension,
        )
        self._store: EmbeddedVectorStore = (
            QdrantVectorStore(settings.qdrant_url, settings.qdrant_api_key, settings.qdrant_collection)
            if settings.qdrant_url
            else EmbeddedVectorStore()
        )

    # -- scoring -----------------------------------------------------------

    @staticmethod
    def reciprocal_rank_fusion(
        rankings: Iterable[list[tuple[int, float]]], *, k: int = 60
    ) -> dict[int, float]:
        fused: dict[int, float] = {}
        for ranking in rankings:
            for rank, (idx, _) in enumerate(ranking):
                fused[idx] = fused.get(idx, 0.0) + 1.0 / (k + rank + 1)
        return fused

    @staticmethod
    def rerank_score(
        record: LiteratureRecord, fusion_score: float, *, name_a: str, name_b: str
    ) -> tuple[float, dict]:
        """Feature-based reranking.

        The decisive feature is whether the record mentions **both**
        ingredients: for this platform a record about the pair is far more
        valuable than a highly-ranked record about one of them, and pure
        similarity scoring does not capture that.
        """
        text = f"{record.title} {record.abstract or ''}".lower()
        has_a = name_a.lower() in text
        has_b = name_b.lower() in text
        both = has_a and has_b

        features = {
            "fusion": round(fusion_score, 6),
            "mentions_both": both,
            "has_abstract": bool(record.abstract),
            "is_open_access": record.is_open_access,
            "recency_years": None,
            "design_bonus": 0.0,
        }
        score = fusion_score * 10.0
        if both:
            score += 3.0
        elif has_a or has_b:
            score += 0.5
        if record.abstract:
            score += 0.3
        design = " ".join(record.publication_type).lower()
        if any(t in design for t in ("randomized controlled trial", "clinical trial", "meta-analysis")):
            features["design_bonus"] = 1.0
            score += 1.0
        if record.publication_year:
            age = max(0, 2026 - record.publication_year)
            features["recency_years"] = age
            # Mild recency preference; capped so an older definitive study is
            # not buried by a recent irrelevant one.
            score += max(0.0, 0.8 - 0.02 * age)
        if record.cited_by_count:
            score += min(0.7, math.log1p(record.cited_by_count) / 10.0)
        return score, features

    # -- main entry point --------------------------------------------------

    async def retrieve(
        self,
        name_a: str,
        name_b: str,
        *,
        therapeutic_area: str | None = None,
        corpus: list[LiteratureRecord] | None = None,
        max_results: int | None = None,
    ) -> RetrievalResult:
        result = RetrievalResult()
        limit = max_results or self.settings.literature_max_results
        queries = plan_queries(name_a, name_b, therapeutic_area=therapeutic_area)

        # --- 1-2. retrieve -------------------------------------------------
        records: list[LiteratureRecord] = list(corpus or [])
        query_tags: dict[str, set[str]] = {}

        if self._pmc is not None:
            for spec in queries:
                found = await self._pmc.search(spec["query"], page_size=max(5, limit // 3))
                result.queries_run.append(
                    {**spec, "results": len(found), "executed": True}
                )
                for rec in found:
                    key = rec.pmid or rec.doi or rec.external_id
                    query_tags.setdefault(key, set()).update(spec["tags"].split(","))
                    records.append(rec)
            result.source_statuses.extend(self._pmc.statuses)
            self._pmc.statuses = []
        else:
            for spec in queries:
                result.queries_run.append({**spec, "results": 0, "executed": False})
            result.notes.append(
                "Europe PMC was not queried in this run, so no literature was retrieved. "
                "Findings rest on the offline curated reference table and on model "
                "predictions only. Literature-derived evidence is absent, not negative."
            )
            result.source_statuses.append(
                SourceStatus(
                    source="Europe PMC",
                    status="offline_fallback",
                    detail="Literature source not queried; no external literature available in this run.",
                )
            )

        # --- deduplicate on the strongest available identifier -------------
        unique: dict[str, LiteratureRecord] = {}
        for rec in records:
            key = rec.pmid or rec.doi or f"{rec.source}:{rec.external_id}" or rec.title
            if key not in unique:
                unique[key] = rec
        records = list(unique.values())
        result.records = records

        if not records:
            result.index_stats = {
                "n_records": 0,
                "n_chunks": 0,
                "embedder": self._embedder.describe(),
                "vector_backend": self._store.backend,
                "lexical_backend": "bm25_inline",
            }
            return result

        # --- 3-4. clean and chunk ------------------------------------------
        chunks: list[Chunk] = []
        for i, rec in enumerate(records):
            chunks.extend(chunk_record(rec, i))
        texts = [c.text for c in chunks]

        # --- 5-6. embed and index ------------------------------------------
        self._embedder.fit(texts)
        vectors = self._embedder.encode(texts)
        self._store.upsert(vectors)
        bm25 = Bm25Index().fit(texts)

        # --- 7-9. hybrid search per query, then fuse -----------------------
        per_query_rankings: list[list[tuple[int, float]]] = []
        for spec in queries:
            plain = spec["query"].replace('"', "").replace(" AND ", " ").replace(" OR ", " ")
            per_query_rankings.append(bm25.search(plain, top_k=60))
            if self._embedder.dimension:
                qv = self._embedder.encode([plain])
                per_query_rankings.append(self._store.search(qv[0], top_k=60))

        fused_chunks = self.reciprocal_rank_fusion(per_query_rankings)

        # Aggregate chunk scores up to their parent record.
        record_scores: dict[int, float] = {}
        for chunk_idx, score in fused_chunks.items():
            rec_idx = chunks[chunk_idx].record_index
            record_scores[rec_idx] = max(record_scores.get(rec_idx, 0.0), score)
        for i in range(len(records)):
            record_scores.setdefault(i, 0.0)

        # --- 10. rerank ----------------------------------------------------
        grader = self._pmc or EuropePmcClient()
        scored: list[tuple[float, int, dict]] = []
        for i, rec in enumerate(records):
            score, features = self.rerank_score(
                rec, record_scores.get(i, 0.0), name_a=name_a, name_b=name_b
            )
            scored.append((score, i, features))
        scored.sort(key=lambda t: -t[0])

        # --- 11. grade and emit evidence -----------------------------------
        for rank, (score, idx, features) in enumerate(scored[:limit]):
            rec = records[idx]
            key = rec.pmid or rec.doi or rec.external_id
            tags = sorted(query_tags.get(key, set())) or ["retrieved"]
            if features["mentions_both"] and "combination" not in tags:
                tags.append("combination")
            if not features["mentions_both"] and "combination" in tags:
                # Retrieved by a pair query but only names one ingredient: the
                # combination tag would overstate its relevance.
                tags.remove("combination")
                tags.append("single_ingredient")
            item = grader.to_evidence(rec, evidence_id=f"lit-{rank:03d}-{idx}", tags=tags)
            item.relevance = round(score, 4)
            if not features["has_abstract"]:
                item.limitations.append(
                    "Relevance was judged from the title alone, since no abstract was "
                    "available from the source."
                )
            result.evidence.append(item)

        result.index_stats = {
            "n_records": len(records),
            "n_chunks": len(chunks),
            "n_queries": len(queries),
            "embedder": self._embedder.describe(),
            "vector_backend": self._store.backend,
            "lexical_backend": "bm25_inline",
            "fusion": "reciprocal_rank_fusion(k=60)",
            "reranker": "feature_based (both-ingredient mention, study design, recency, citations)",
            "n_mentioning_both": sum(1 for _, _, f in scored if f["mentions_both"]),
        }
        if result.index_stats["n_mentioning_both"] == 0:
            result.notes.append(
                "No retrieved record mentions both ingredients. Literature about the "
                "combination itself was not found, so combination-specific conclusions "
                "cannot be drawn from the retrieved corpus."
            )
        return result


__all__ = [
    "Bm25Index",
    "Chunk",
    "EmbeddedVectorStore",
    "EvidenceRetriever",
    "QdrantVectorStore",
    "RetrievalResult",
    "chunk_record",
    "clean_text",
    "plan_queries",
    "tokenize",
]
