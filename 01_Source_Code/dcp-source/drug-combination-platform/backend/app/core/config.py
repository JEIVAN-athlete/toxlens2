"""Environment-driven configuration.

Every externally variable value — database URL, service endpoints, credentials,
feature switches — is read from the environment with a safe default. No credential
is ever hardcoded, and ``debug`` is refused outright in a production environment
rather than being silently honoured.

Backend selection is explicit: ``RELATIONAL_BACKEND``, ``GRAPH_BACKEND`` and
``VECTOR_BACKEND`` choose between the embedded stores (which need no servers) and
PostgreSQL / Neo4j / Qdrant. The health endpoint reports which backend is actually
live, so a fallback can never be mistaken for the real thing.
"""
from __future__ import annotations

from functools import lru_cache
from pathlib import Path

from pydantic import Field, field_validator, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

BACKEND_ROOT = Path(__file__).resolve().parents[2]
REPO_ROOT = BACKEND_ROOT.parent


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=(REPO_ROOT / ".env", BACKEND_ROOT / ".env"),
        env_file_encoding="utf-8",
        extra="ignore",
        case_sensitive=False,
    )

    # ---- application ----------------------------------------------------
    app_name: str = "ToxLens — Drug Combination Intelligence"
    app_version: str = "1.0.0"
    environment: str = Field(default="development")
    debug: bool = Field(default=False)
    log_level: str = Field(default="INFO")
    log_json: bool = Field(default=False)
    api_prefix: str = "/api/v1"
    cors_origins: str = Field(
        default="http://localhost:5173,http://127.0.0.1:5173,http://localhost:4173"
    )

    # ---- relational store ------------------------------------------------
    relational_backend: str = Field(default="sqlite", description="sqlite | postgresql")
    # Left empty by default and derived from DATA_DIR after validation, so that
    # moving DATA_DIR moves the database with it. Set it explicitly to point at
    # PostgreSQL: postgresql+asyncpg://user:pass@host:5432/db
    database_url: str = Field(default="")
    database_echo: bool = Field(default=False)

    # ---- graph store -----------------------------------------------------
    graph_backend: str = Field(default="embedded", description="embedded | neo4j")
    neo4j_uri: str = Field(default="")
    neo4j_user: str = Field(default="neo4j")
    neo4j_password: str = Field(default="")
    neo4j_database: str = Field(default="neo4j")

    # ---- vector store ----------------------------------------------------
    vector_backend: str = Field(default="embedded", description="embedded | qdrant")
    qdrant_url: str = Field(default="")
    qdrant_api_key: str = Field(default="")
    qdrant_collection: str = Field(default="dcp_evidence")

    # ---- embeddings ------------------------------------------------------
    # "local_tfidf_svd" fits a TF-IDF + truncated-SVD projection on the indexed
    # corpus: a genuine dense representation computed locally, with no download.
    # "sentence_transformers" uses a pretrained encoder when one is installed.
    embedding_provider: str = Field(default="local_tfidf_svd")
    embedding_model_name: str = Field(default="sentence-transformers/all-MiniLM-L6-v2")
    embedding_dimension: int = Field(default=256)

    # ---- external evidence sources --------------------------------------
    enable_external_sources: bool = Field(default=True)
    pubchem_base_url: str = Field(default="https://pubchem.ncbi.nlm.nih.gov/rest/pug")
    chembl_base_url: str = Field(default="https://www.ebi.ac.uk/chembl/api/data")
    europepmc_base_url: str = Field(
        default="https://www.ebi.ac.uk/europepmc/webservices/rest"
    )
    openfda_base_url: str = Field(default="https://api.fda.gov/drug")
    openfda_api_key: str = Field(default="")
    external_timeout_seconds: float = Field(default=20.0)
    external_max_retries: int = Field(default=2)
    external_requests_per_second: float = Field(default=3.0)
    external_user_agent: str = Field(
        default=(
            "DrugCombinationPlatform/1.0 (research decision-support; "
            "contact: set CONTACT_EMAIL)"
        )
    )
    http_cache_ttl_seconds: int = Field(default=86400)

    # ---- analysis behaviour ---------------------------------------------
    literature_max_results: int = Field(default=25)
    retrieval_top_k: int = Field(default=12)
    max_concurrent_analyses: int = Field(default=2)
    applicability_threshold: float = Field(default=0.30)

    # ---- filesystem ------------------------------------------------------
    data_dir: Path = Field(default=REPO_ROOT / "data")

    # -- derived paths -----------------------------------------------------
    @property
    def repo_root(self) -> Path:
        return REPO_ROOT

    @property
    def backend_root(self) -> Path:
        return BACKEND_ROOT

    @property
    def model_artifacts_dir(self) -> Path:
        return REPO_ROOT / "model_artifacts"

    @property
    def dataset_raw_dir(self) -> Path:
        return REPO_ROOT / "datasets" / "raw"

    @property
    def dataset_processed_dir(self) -> Path:
        return REPO_ROOT / "datasets" / "processed"

    @property
    def dataset_manifest_dir(self) -> Path:
        return REPO_ROOT / "datasets" / "manifests"

    @property
    def cache_dir(self) -> Path:
        return Path(self.data_dir) / "cache"

    @property
    def report_dir(self) -> Path:
        return Path(self.data_dir) / "reports"

    @property
    def cors_origin_list(self) -> list[str]:
        return [o.strip() for o in self.cors_origins.split(",") if o.strip()]

    @property
    def is_production(self) -> bool:
        return self.environment == "production"

    @property
    def resolved_database_url(self) -> str:
        """DATABASE_URL wins; otherwise a SQLite file under the data directory."""
        return self.database_url

    # -- validation --------------------------------------------------------
    @field_validator("environment")
    @classmethod
    def _valid_environment(cls, value: str) -> str:
        allowed = {"development", "test", "staging", "production"}
        if value not in allowed:
            raise ValueError(f"ENVIRONMENT must be one of {sorted(allowed)}")
        return value

    @field_validator("relational_backend")
    @classmethod
    def _valid_relational(cls, value: str) -> str:
        allowed = {"sqlite", "postgresql", "postgres"}
        if value.lower() not in allowed:
            raise ValueError(f"RELATIONAL_BACKEND must be one of {sorted(allowed)}")
        return value.lower()

    @field_validator("graph_backend")
    @classmethod
    def _valid_graph(cls, value: str) -> str:
        allowed = {"embedded", "local", "neo4j"}
        if value.lower() not in allowed:
            raise ValueError(f"GRAPH_BACKEND must be one of {sorted(allowed)}")
        return value.lower()

    @field_validator("vector_backend")
    @classmethod
    def _valid_vector(cls, value: str) -> str:
        allowed = {"embedded", "local", "qdrant"}
        if value.lower() not in allowed:
            raise ValueError(f"VECTOR_BACKEND must be one of {sorted(allowed)}")
        return value.lower()

    @model_validator(mode="after")
    def _derive_database_url(self) -> "Settings":
        """Default the database to a SQLite file inside DATA_DIR.

        Deriving it here rather than at class-definition time keeps DATA_DIR
        authoritative: a deployment that relocates its data directory does not
        end up with the database in one place and the caches in another.
        """
        if not self.database_url:
            self.database_url = (
                f"sqlite+aiosqlite:///{Path(self.data_dir).resolve() / 'platform.db'}"
            )
        return self

    @field_validator("embedding_provider")
    @classmethod
    def _valid_embedding(cls, value: str) -> str:
        allowed = {"local_tfidf_svd", "sentence_transformers"}
        if value not in allowed:
            raise ValueError(f"EMBEDDING_PROVIDER must be one of {sorted(allowed)}")
        return value

    def ensure_directories(self) -> None:
        for path in (
            self.data_dir,
            self.cache_dir,
            self.report_dir,
            self.dataset_raw_dir,
            self.dataset_processed_dir,
            self.dataset_manifest_dir,
            self.model_artifacts_dir,
        ):
            Path(path).mkdir(parents=True, exist_ok=True)

    def describe_backends(self) -> dict[str, str]:
        return {
            "relational": self.relational_backend,
            "graph": "neo4j" if (self.graph_backend == "neo4j" and self.neo4j_uri) else "embedded",
            "vector": "qdrant" if (self.vector_backend == "qdrant" and self.qdrant_url) else "embedded",
            "embeddings": self.embedding_provider,
        }


@lru_cache
def get_settings() -> Settings:
    settings = Settings()
    if settings.is_production and settings.debug:
        raise RuntimeError(
            "DEBUG must be false when ENVIRONMENT=production; refusing to start with "
            "debug enabled in production."
        )
    settings.ensure_directories()
    return settings


def reset_settings_cache() -> None:
    """Used by tests after mutating the environment."""
    get_settings.cache_clear()
