"""Demo service: healthy endpoints plus deliberate failure modes for the triage agent.

Failure modes:
- `/simulate-error`: every call returns 500 (single failing request).
- `/error-spike`: for a time window, `/work` returns 500 (an incident-shaped 5xx spike).
- `/oom`: starts allocating memory until the container hits its limit and is OOMKilled.
"""

import asyncio
import logging
import os
import random
import threading
import time
from collections.abc import Awaitable, Callable

from fastapi import FastAPI, Query, Request, Response
from fastapi.responses import JSONResponse

from app.logging_config import configure_logging
from app.telemetry import setup_telemetry

configure_logging()
logger = logging.getLogger("demo-app")

app = FastAPI(title="demo-app")
setup_telemetry(app)

MB = 1024 * 1024
# Safety cap so a stray /oom on a laptop cannot eat all RAM. In the cluster the container
# memory limit (256Mi) is hit long before this.
OOM_CAP_MB = int(os.getenv("OOM_CAP_MB", "4096"))
SPIKE_MAX_SECONDS = 300

_spike_until = 0.0  # monotonic deadline; /work fails while time.monotonic() < this
_oom_started = False
_hog: list[bytearray] = []  # keeps allocations alive so they are not freed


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


@app.get("/work", response_model=None)
async def work() -> dict[str, float] | JSONResponse:
    """Simulate a normal unit of work with variable latency (500 during an error spike)."""
    if time.monotonic() < _spike_until:
        logger.error(
            "work failed during error spike",
            extra={"error_type": "ErrorSpike", "endpoint": "/work"},
        )
        return JSONResponse(status_code=500, content={"error": "error spike"})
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


@app.get("/error-spike")
async def error_spike(
    duration_seconds: int = Query(default=60, ge=1, le=SPIKE_MAX_SECONDS),
) -> JSONResponse:
    """Fault injection: `/work` returns 500 for the next `duration_seconds`."""
    global _spike_until
    _spike_until = time.monotonic() + duration_seconds
    logger.warning(
        "error spike started",
        extra={"error_type": "ErrorSpike", "duration_seconds": duration_seconds},
    )
    return JSONResponse(
        status_code=202,
        content={"status": "error spike started", "duration_seconds": duration_seconds},
    )


def _consume_memory() -> None:
    """Allocate and touch 1 MiB chunks (so pages are really committed) until the cap."""
    while len(_hog) < OOM_CAP_MB:
        _hog.append(bytearray(MB))
        if len(_hog) % 32 == 0:
            logger.warning("memory usage growing", extra={"allocated_mb": len(_hog)})
        time.sleep(0.05)
    logger.error("oom cap reached without being killed", extra={"allocated_mb": len(_hog)})


@app.get("/oom")
async def oom() -> JSONResponse:
    """Fault injection: leak memory in a background thread until the container is OOMKilled."""
    global _oom_started
    if _oom_started:
        return JSONResponse(status_code=409, content={"status": "already allocating memory"})
    _oom_started = True
    logger.error("oom fault injected", extra={"error_type": "MemoryLeak", "endpoint": "/oom"})
    threading.Thread(target=_consume_memory, daemon=True).start()
    return JSONResponse(status_code=202, content={"status": "allocating memory until OOMKilled"})
