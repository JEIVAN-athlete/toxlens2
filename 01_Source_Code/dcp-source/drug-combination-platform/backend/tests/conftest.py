"""Test configuration.

Each test session runs against its own temporary SQLite database and its own
cache directory, so a test run never touches a developer's working data and two
runs cannot interfere with each other.
"""
from __future__ import annotations

import os
import tempfile
from pathlib import Path

import pytest

_TMP = Path(tempfile.mkdtemp(prefix="dcp-tests-"))
os.environ.setdefault("ENVIRONMENT", "test")
os.environ.setdefault("DATABASE_URL", f"sqlite+aiosqlite:///{_TMP / 'test.db'}")
os.environ.setdefault("DATA_DIR", str(_TMP))
# External sources are off by default in tests: a test that depends on the
# network is not a test of this platform, and the honest-degradation paths are
# exactly what we want exercised.
os.environ.setdefault("ENABLE_EXTERNAL_SOURCES", "false")


@pytest.fixture(scope="session")
def tmp_root() -> Path:
    return _TMP


@pytest.fixture(scope="session")
def settings():
    from app.core.config import get_settings

    return get_settings()


@pytest.fixture()
def resolver():
    from app.services.drug_normalization.resolver import DrugResolver

    return DrugResolver()


@pytest.fixture()
def predictor(settings):
    from app.ml.inference.predictor import ToxicityPredictor

    return ToxicityPredictor(settings.model_artifacts_dir)


@pytest.fixture()
async def resolved_pair(resolver):
    """Warfarin and ibuprofen: both in the curated catalogue, offline-resolvable."""
    a = await resolver.resolve("warfarin")
    b = await resolver.resolve("ibuprofen")
    return a, b


@pytest.fixture(scope="session")
def client():
    from fastapi.testclient import TestClient

    from app.main import app

    with TestClient(app) as c:
        yield c
