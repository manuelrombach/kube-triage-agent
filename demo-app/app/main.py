"""Demo service: healthy endpoints plus a deliberate failure mode for the triage agent."""

import asyncio
import logging
import random
import time
from collections.abc import Awaitable, Callable

from fastapi import FastAPI, Request, Response
from fastapi.responses import JSONResponse

from app.logging_config import configure_logging
from app.telemetry import setup_telemetry

configure_logging()
logger = logging.getLogger("demo-app")

app = FastAPI(title="demo-app")
setup_telemetry(app)


@app.middleware("http")
async def access_log_middleware(
    request: Request, call_next: Callable[[Request], Awaitable[Response]]
) -> Response:
    start = time.perf_counter()
    status = 500
    try:
        response = await call_next(request)
        status = response.status_code
        return response
    finally:
        # Use the route template (not the raw URL) to keep label cardinality low.
        route = request.scope.get("route")
        path = getattr(route, "path", request.url.path)
        logger.info(
            "request completed",
            extra={
                "method": request.method,
                "path": path,
                "status": status,
                "duration_ms": round((time.perf_counter() - start) * 1000, 2),
            },
        )


@app.get("/health")
async def health() -> dict[str, str]:
    return {"status": "ok"}


@app.get("/work")
async def work() -> dict[str, float]:
    """Simulate a normal unit of work with variable latency."""
    delay = random.uniform(0.05, 0.3)
    await asyncio.sleep(delay)
    return {"delay_seconds": round(delay, 3)}


@app.get("/simulate-error")
async def simulate_error() -> JSONResponse:
    """Deliberate failure: returns HTTP 500 and emits a structured error log."""
    logger.error(
        "simulated failure",
        extra={"error_type": "SimulatedError", "endpoint": "/simulate-error"},
    )
    return JSONResponse(status_code=500, content={"error": "simulated failure"})

