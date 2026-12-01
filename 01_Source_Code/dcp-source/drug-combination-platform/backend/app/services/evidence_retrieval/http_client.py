"""Shared async HTTP client for public scientific APIs.

Responsibilities, all of which the legacy project lacked:

* **Courtesy rate limiting** — PubChem asks for no more than 5 requests per
  second and will block clients that ignore it. A shared token bucket keeps the
  whole process inside the limit.
* **Identification** — NCBI asks that automated tools identify themselves in
  the User-Agent.
* **Bounded retries with backoff** on transport errors and 5xx/429 only. A 404
  is an answer, not a failure, and is never retried.
* **On-disk response cache** so repeated analyses of the same ingredient do not
  re-hit a public service.
* **Explicit degradation.** When a host is unreachable the call returns
  ``None`` and records a ``SourceStatus`` of ``unavailable``. Nothing is
  invented to fill the gap, and the status propagates to the UI.

Note on sandboxed environments: if outbound access to these hosts is blocked,
every client here reports ``unavailable`` and the platform continues with its
offline curated reference data, clearly labelled as such.
"""

from __future__ import annotations

import asyncio
import hashlib
import json
import time
from pathlib import Path
from typing import Any

import httpx

from app.core.config import get_settings
from app.core.errors import SourceStatus
from app.core.logging import get_logger

logger = get_logger(__name__)

RETRYABLE_STATUS = {429, 500, 502, 503, 504}


class RateLimiter:
    """Process-wide token bucket, shared by every public-API client."""

    def __init__(self, requests_per_second: float) -> None:
        self._min_interval = 1.0 / max(requests_per_second, 0.1)
        self._last = 0.0
        self._lock = asyncio.Lock()

    async def acquire(self) -> None:
        async with self._lock:
            now = time.monotonic()
            wait = self._min_interval - (now - self._last)
            if wait > 0:
                await asyncio.sleep(wait)
            self._last = time.monotonic()


class ResponseCache:
    """Simple TTL'd on-disk JSON cache keyed by request URL."""

    def __init__(self, directory: Path, ttl_seconds: int) -> None:
        self.directory = directory
        self.ttl = ttl_seconds
        self.directory.mkdir(parents=True, exist_ok=True)

    def _path(self, key: str) -> Path:
        digest = hashlib.sha256(key.encode()).hexdigest()[:32]
        return self.directory / f"{digest}.json"

    def get(self, key: str) -> Any | None:
        path = self._path(key)
        if not path.is_file():
            return None
        try:
            payload = json.loads(path.read_text())
        except Exception:
            return None
        if time.time() - payload.get("_cached_at", 0) > self.ttl:
            return None
        return payload.get("body")

    def set(self, key: str, body: Any) -> None:
        try:
            self._path(key).write_text(
                json.dumps({"_cached_at": time.time(), "body": body})
            )
        except OSError as exc:  # a full or read-only disk must not break analysis
            logger.warning("Response cache write failed: %s", exc)


class ScientificApiClient:
    """Base class providing fetch-with-degradation semantics."""

    #: Overridden by subclasses; used in SourceStatus and logs.
    source_name: str = "external"

    def __init__(
        self,
        *,
        client: httpx.AsyncClient | None = None,
        limiter: RateLimiter | None = None,
        cache: ResponseCache | None = None,
    ) -> None:
        settings = get_settings()
        self.settings = settings
        self._own_client = client is None
        self._client = client or httpx.AsyncClient(
            timeout=httpx.Timeout(settings.external_timeout_seconds),
            headers={
                "User-Agent": settings.external_user_agent,
                "Accept": "application/json",
            },
            follow_redirects=True,
        )
        self._limiter = limiter or RateLimiter(settings.external_requests_per_second)
        self._cache = cache or ResponseCache(
            settings.repo_root / "backend" / ".http_cache",
            settings.http_cache_ttl_seconds,
        )
        self.statuses: list[SourceStatus] = []

    async def aclose(self) -> None:
        if self._own_client:
            await self._client.aclose()

    async def __aenter__(self) -> "ScientificApiClient":
        return self

    async def __aexit__(self, *exc: object) -> None:
        await self.aclose()

    def _record(
        self, status: str, detail: str | None, *, records: int = 0, latency_ms: int | None = None
    ) -> None:
        self.statuses.append(
            SourceStatus(
                source=self.source_name,
                status=status,
                detail=detail,
                records_returned=records,
                latency_ms=latency_ms,
            )
        )

    async def get_json(
        self,
        url: str,
        *,
        params: dict[str, Any] | None = None,
        use_cache: bool = True,
    ) -> Any | None:
        """GET and parse JSON. Returns ``None`` on any non-answer.

        A ``None`` return means "this source could not answer", and the caller
        must treat the information as absent rather than substituting a value.
        """
        if not self.settings.enable_external_sources:
            self._record("disabled", "External sources disabled by configuration.")
            return None

        request = self._client.build_request("GET", url, params=params)
        key = str(request.url)

        if use_cache and (cached := self._cache.get(key)) is not None:
            self._record("live", "Served from local response cache.", records=1)
            return cached

        attempts = self.settings.external_max_retries + 1
        last_detail = "unknown error"

        for attempt in range(attempts):
            await self._limiter.acquire()
            started = time.monotonic()
            try:
                response = await self._client.send(request)
            except (httpx.TransportError, httpx.InvalidURL) as exc:
                last_detail = f"{type(exc).__name__}: {exc}"
                logger.warning(
                    "%s unreachable (attempt %d/%d): %s",
                    self.source_name,
                    attempt + 1,
                    attempts,
                    last_detail,
                    extra={"source": self.source_name, "status": "transport_error"},
                )
                if attempt + 1 < attempts:
                    await asyncio.sleep(0.6 * (2**attempt))
                continue

            latency_ms = int((time.monotonic() - started) * 1000)

            if response.status_code == 404:
                self._record("live", "Source reachable; no record found.", latency_ms=latency_ms)
                return None

            if response.status_code in RETRYABLE_STATUS:
                last_detail = f"HTTP {response.status_code}"
                if attempt + 1 < attempts:
                    await asyncio.sleep(0.6 * (2**attempt))
                    continue
                self._record("unavailable", last_detail, latency_ms=latency_ms)
                return None

            if response.status_code >= 400:
                self._record(
                    "unavailable",
                    f"HTTP {response.status_code}: {response.text[:200]}",
                    latency_ms=latency_ms,
                )
                return None

            try:
                body = response.json()
            except (json.JSONDecodeError, ValueError) as exc:
                self._record("unavailable", f"Malformed JSON: {exc}", latency_ms=latency_ms)
                return None

            if use_cache:
                self._cache.set(key, body)
            self._record("live", None, records=1, latency_ms=latency_ms)
            return body

        self._record("unavailable", f"All {attempts} attempts failed: {last_detail}")
        return None


__all__ = ["RateLimiter", "ResponseCache", "ScientificApiClient"]
