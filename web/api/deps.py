"""Shared engine and cache lifecycle for the web process."""

from __future__ import annotations

import logging
import threading
from collections.abc import AsyncIterator
from collections.abc import Callable as CallableABC
from concurrent.futures import ThreadPoolExecutor
from contextlib import asynccontextmanager
from dataclasses import dataclass, field
from typing import Any, TypeVar

from fastapi import FastAPI, HTTPException

from swindlefish.cache import EvalCache
from swindlefish.engines.maia import MaiaPool
from swindlefish.engines.stockfish import StockfishEngine
from swindlefish.opponent import MaiaOpponent
from swindlefish.winprob.model import FittedWinProb

logger = logging.getLogger(__name__)
T = TypeVar("T")


@dataclass
class AnalysisContext:
    """The warm analysis resources shared by every request and prefetch job."""

    engine: Any
    opponent: Any
    winprob: Any
    cache: Any
    pool: Any = None
    lock: threading.Lock = field(default_factory=threading.Lock)
    executor: ThreadPoolExecutor | None = field(default=None, repr=False)

    def run(self, operation: CallableABC[[], T]) -> T:
        """Run engine/cache work on the thread that created those resources."""
        if self.executor is None:
            return operation()
        return self.executor.submit(operation).result()

    def _close_resources(self) -> None:
        for resource in (self.engine, self.pool, self.cache):
            if resource is None:
                continue
            try:
                resource.close()
            except Exception:  # noqa: BLE001
                logger.exception("failed to close %r", resource)

    def close(self) -> None:
        """Tear down each owned resource, tolerating partial construction."""
        if self.executor is None:
            self._close_resources()
            return
        try:
            self.run(self._close_resources)
        finally:
            self.executor.shutdown(wait=True, cancel_futures=True)
            self.executor = None


_CONTEXT: AnalysisContext | None = None


def _build_resources() -> tuple[StockfishEngine, MaiaPool, FittedWinProb, EvalCache]:
    """Build thread-affine resources together on their permanent owner thread."""
    cache = EvalCache()
    engine: StockfishEngine | None = None
    pool: MaiaPool | None = None
    try:
        engine = StockfishEngine(cache=cache)
        pool = MaiaPool()
        winprob = FittedWinProb.load()
    except Exception:
        if engine is not None:
            engine.close()
        if pool is not None:
            pool.close()
        cache.close()
        raise
    return engine, pool, winprob, cache


def build_context() -> AnalysisContext:
    """Create the process-wide resources on one dedicated owner thread."""
    executor = ThreadPoolExecutor(max_workers=1, thread_name_prefix="analysis")
    try:
        engine, pool, winprob, cache = executor.submit(_build_resources).result()
    except Exception:
        executor.shutdown(wait=True, cancel_futures=True)
        raise
    return AnalysisContext(
        engine=engine,
        opponent=MaiaOpponent(pool=pool),
        winprob=winprob,
        cache=cache,
        pool=pool,
        executor=executor,
    )


@asynccontextmanager
async def lifespan(app: FastAPI) -> AsyncIterator[None]:
    """Create resources once at startup and close them at shutdown."""
    del app
    global _CONTEXT
    try:
        _CONTEXT = build_context()
    except Exception:  # noqa: BLE001
        logger.exception("analysis engines unavailable; scoring endpoints will return 503")
        _CONTEXT = None
    try:
        yield
    finally:
        if _CONTEXT is not None:
            _CONTEXT.close()
        _CONTEXT = None


def get_analysis_context() -> AnalysisContext:
    """Return the live resources or a diagnostic service-unavailable response."""
    if _CONTEXT is None:
        raise HTTPException(
            status_code=503,
            detail=(
                "Analysis engines unavailable. Check that stockfish and lc0 are on PATH, "
                "Maia weights exist in engines/weights, and data/winprob_fit.json exists."
            ),
        )
    return _CONTEXT


def get_context_or_none() -> AnalysisContext | None:
    """Return the live context for best-effort background work."""
    return _CONTEXT
