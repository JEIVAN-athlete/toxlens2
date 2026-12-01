"""Drug resolution and autocomplete endpoints."""

from __future__ import annotations

import httpx
from fastapi import APIRouter, Query, Request

from app.core.config import get_settings
from app.core.errors import DuplicateIngredientsError
from app.schemas.api import DrugResolveRequest, SuggestionItem
from app.services.drug_normalization.resolver import DrugResolver, check_distinct
from app.services.evidence_retrieval.sources import ChemblClient, PubChemClient

router = APIRouter(prefix="/drugs", tags=["drugs"])


def _resolver(request: Request) -> tuple[DrugResolver, httpx.AsyncClient | None]:
    settings = get_settings()
    if not settings.enable_external_sources:
        return DrugResolver(), None
    client: httpx.AsyncClient = request.app.state.http_client
    return (
        DrugResolver(
            pubchem=PubChemClient(client=client), chembl=ChemblClient(client=client)
        ),
        client,
    )


@router.get("/suggest", response_model=list[SuggestionItem])
async def suggest(
    q: str = Query(min_length=1, max_length=120, description="Name prefix or fragment."),
    limit: int = Query(default=12, ge=1, le=50),
) -> list[SuggestionItem]:
    """Autocomplete over the offline curated catalogue.

    Deliberately offline-only: an autocomplete that hits a public API on every
    keystroke would breach rate limits and be slower than the user types.
    """
    return [SuggestionItem(**s) for s in DrugResolver.suggest(q, limit=limit)]


@router.post("/resolve")
async def resolve(payload: DrugResolveRequest, request: Request) -> dict:
    """Resolve one ingredient name or structure to a normalised identity."""
    resolver, _ = _resolver(request)
    resolved = await resolver.resolve(payload.query)
    return {
        "ingredient": resolved.model_dump(mode="json"),
        "source_statuses": [s.model_dump() for s in resolved.source_statuses],
    }


@router.post("/resolve-pair")
async def resolve_pair(
    a: DrugResolveRequest, b: DrugResolveRequest, request: Request
) -> dict:
    """Resolve both ingredients and check they are genuinely distinct.

    The frontend calls this on the confirmation step so a duplicate selection
    is caught before an analysis is queued.
    """
    resolver, _ = _resolver(request)
    resolved_a = await resolver.resolve(a.query)
    resolved_b = await resolver.resolve(b.query)
    duplicate = check_distinct(resolved_a, resolved_b)
    if duplicate:
        raise DuplicateIngredientsError(duplicate)
    return {
        "ingredient_a": resolved_a.model_dump(mode="json"),
        "ingredient_b": resolved_b.model_dump(mode="json"),
        "source_statuses": [
            s.model_dump() for s in resolved_a.source_statuses + resolved_b.source_statuses
        ],
    }


__all__ = ["router"]
