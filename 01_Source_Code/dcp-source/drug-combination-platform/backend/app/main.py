"""Application entry point.

Notable differences from the legacy Flask app:

* No ``debug=True``. Debug comes from configuration and defaults to off, so the
  Werkzeug-style interactive debugger is never exposed.
* The model is loaded through a lazy predictor attached to application state at
  startup, rather than at import time with a relative path, so the service
  starts from any working directory and can report model status even when no
  artifacts exist.
* Every error leaves through one typed, structured envelope.
"""

from __future__ import annotations

from contextlib import asynccontextmanager
from typing import AsyncIterator

import httpx
from fastapi import FastAPI, Request
from fastapi.encoders import jsonable_encoder
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse

from app.api.routes import analysis as analysis_routes
from app.api.routes import drugs as drug_routes
from app.api.routes import system as system_routes
from app.core.config import get_settings
from app.core.errors import ErrorCode, ErrorResponse, PlatformError
from app.core.logging import configure_logging, get_logger
from app.database.session import dispose_database, init_database
from app.ml.inference.predictor import InvalidMoleculeError, ToxicityPredictor

logger = get_logger(__name__)

DESCRIPTION = """
An evidence-driven decision-support platform for pharmaceutical R&D. It takes two
proposed active pharmaceutical ingredients and assesses their therapeutic
complementarity, pharmacokinetic and pharmacodynamic interaction potential,
individual and combination-specific toxicity evidence, and formulation
compatibility — reporting the evidence grade behind every statement.

**What this platform does not do.** It does not declare a combination safe or
effective, does not replace laboratory testing, and carries no clinical or
regulatory approval. It serves no drug-combination prediction model: the public
datasets available to it contain single-molecule measurements only, so
combination assessment is evidence-retrieval based. Individual-ingredient
toxicity predictions are never combined into a pair-level score.
"""


@asynccontextmanager
async def lifespan(app: FastAPI) -> AsyncIterator[None]:
    settings = get_settings()
    configure_logging(settings.log_level, json_output=settings.environment != "development")
    logger.info("Starting %s v%s", settings.app_name, settings.app_version)

    await init_database()

    predictor = ToxicityPredictor(settings.model_artifacts_dir)
    available = predictor.available_endpoints
    if available:
        logger.info("Model artifacts found for %d endpoints.", len(available))
    else:
        logger.warning(
            "No model artifacts found in %s. Endpoint predictions will be reported as "
            "unavailable; the platform still runs on evidence retrieval.",
            settings.model_artifacts_dir,
        )
    app.state.predictor = predictor

    app.state.http_client = httpx.AsyncClient(
        timeout=httpx.Timeout(settings.external_timeout_seconds),
        headers={"User-Agent": settings.external_user_agent, "Accept": "application/json"},
        follow_redirects=True,
    )
    try:
        yield
    finally:
        await app.state.http_client.aclose()
        await dispose_database()
        logger.info("Shutdown complete.")


def create_app() -> FastAPI:
    settings = get_settings()
    app = FastAPI(
        title=settings.app_name,
        version=settings.app_version,
        description=DESCRIPTION,
        debug=settings.debug,
        lifespan=lifespan,
        docs_url="/docs",
        redoc_url="/redoc",
        openapi_url="/openapi.json",
    )

    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.cors_origin_list,
        allow_credentials=True,
        allow_methods=["GET", "POST", "OPTIONS"],
        allow_headers=["*"],
    )

    @app.exception_handler(PlatformError)
    async def _platform_error(_: Request, exc: PlatformError) -> JSONResponse:
        return JSONResponse(
            status_code=exc.status_code,
            content=ErrorResponse(
                code=exc.code, message=exc.message, detail=exc.detail
            ).model_dump(mode="json"),
        )

    @app.exception_handler(InvalidMoleculeError)
    async def _invalid_molecule(_: Request, exc: InvalidMoleculeError) -> JSONResponse:
        return JSONResponse(
            status_code=422,
            content=ErrorResponse(
                code=ErrorCode.INVALID_SMILES, message=str(exc)
            ).model_dump(mode="json"),
        )

    @app.exception_handler(RequestValidationError)
    async def _validation(_: Request, exc: RequestValidationError) -> JSONResponse:
        # exc.errors() can carry the original exception object in ``ctx``, which
        # is not JSON-serialisable; encoding it first keeps a model-level
        # validator failure (such as two identical ingredients) a clean 422
        # instead of turning into a 500 inside the error handler itself.
        errors = jsonable_encoder(
            exc.errors(), custom_encoder={Exception: str}, exclude={"input"}
        )
        messages = [e.get("msg") for e in exc.errors() if e.get("msg")]
        return JSONResponse(
            status_code=422,
            content=ErrorResponse(
                code=ErrorCode.VALIDATION_ERROR,
                message=messages[0] if len(messages) == 1 else "Request validation failed.",
                detail={"errors": errors},
            ).model_dump(mode="json"),
        )

    @app.exception_handler(Exception)
    async def _unhandled(_: Request, exc: Exception) -> JSONResponse:
        logger.exception("Unhandled error")
        return JSONResponse(
            status_code=500,
            content=ErrorResponse(
                code=ErrorCode.INTERNAL_ERROR,
                message="An internal error occurred.",
                # The exception type is useful and not sensitive; the message is
                # withheld outside development.
                detail={"type": type(exc).__name__}
                | ({"message": str(exc)} if settings.debug else {}),
            ).model_dump(mode="json"),
        )

    app.include_router(system_routes.router, prefix=settings.api_prefix)
    app.include_router(drug_routes.router, prefix=settings.api_prefix)
    app.include_router(analysis_routes.router, prefix=settings.api_prefix)

    @app.get("/", include_in_schema=False)
    async def root() -> dict:
        return {
            "name": settings.app_name,
            "version": settings.app_version,
            "docs": "/docs",
            "api": settings.api_prefix,
        }

    return app


app = create_app()
