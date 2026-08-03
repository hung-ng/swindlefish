"""Warm the shared evaluation cache ahead of the current board position."""

from __future__ import annotations

import logging
import threading
from collections.abc import Callable, Sequence
from concurrent.futures import Executor, Future

from swindlefish.scoring import GameContext

logger = logging.getLogger(__name__)


class PrefetchJob:
    """A cancellable background cache-warming pass."""

    def __init__(self, total: int) -> None:
        self.total = total
        self.completed = 0
        self._cancelled = threading.Event()
        self._finished = threading.Event()
        self._future: Future[None] | None = None

    @property
    def done(self) -> bool:
        return self._finished.is_set()

    @property
    def cancelled(self) -> bool:
        return self._cancelled.is_set()

    def cancel(self) -> None:
        self._cancelled.set()

    def wait(self, timeout: float | None = None) -> bool:
        return self._finished.wait(timeout=timeout)


def _default_score(context, fen: str, game_ctx: GameContext) -> None:
    from web.api.services.analyze import analyze_position

    context.run(lambda: analyze_position(context, fen=fen, ctx=game_ctx))


def start_prefetch(
    context,
    requests: Sequence[tuple[str, GameContext]],
    *,
    executor: Executor,
    score: Callable[[object, str, GameContext], object] = _default_score,
) -> PrefetchJob:
    """Schedule a best-effort warming pass and return its handle."""
    job = PrefetchJob(total=len(requests))

    def run() -> None:
        try:
            for fen, game_ctx in requests:
                if job.cancelled:
                    break
                try:
                    score(context, fen, game_ctx)
                except Exception:  # noqa: BLE001
                    logger.debug("prefetch failed for %s", fen, exc_info=True)
                job.completed += 1
        finally:
            job._finished.set()

    job._future = executor.submit(run)
    return job
