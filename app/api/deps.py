"""What a route receives besides the request itself."""

from typing import Annotated

from fastapi import Depends, Request

from app.context import AppContext
from app.timings import Timings


def get_context(request: Request) -> AppContext:
    context: AppContext = request.app.state.context
    return context


def get_timings() -> Timings:
    """Created when the request starts, so `total` covers the whole of it."""
    return Timings()


Context = Annotated[AppContext, Depends(get_context)]
RequestTimings = Annotated[Timings, Depends(get_timings)]
