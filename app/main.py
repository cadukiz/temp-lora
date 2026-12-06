"""The application: how it is put together, and its startup and shutdown."""

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from fastapi import FastAPI

from app.api import callers, calls
from app.clock import Clock
from app.config import Settings
from app.context import create_context
from app.errors import add_error_handlers
from app.workflow.client import ModelClient


def create_app(
    settings: Settings | None = None,
    *,
    clock: Clock | None = None,
    model: ModelClient | None = None,
) -> FastAPI:
    context = create_context(settings, clock=clock, model=model)

    @asynccontextmanager
    async def lifespan(app: FastAPI) -> AsyncIterator[None]:
        yield
        await context.close()

    app = FastAPI(
        title="Harbour Street Vets caller card",
        version="1.0.0",
        summary="When the phone rings, the card says who is calling and why.",
        lifespan=lifespan,
    )
    app.state.context = context
    add_error_handlers(app)
    app.include_router(calls.router)
    app.include_router(callers.router)
    return app


app = create_app()
