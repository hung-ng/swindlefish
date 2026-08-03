from __future__ import annotations

import threading
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import pytest
from fastapi import HTTPException

import web.api.deps as deps
from swindlefish.cache import EvalCache, canonical_params


class _Closable:
    def __init__(self) -> None:
        self.closed = False

    def close(self) -> None:
        self.closed = True


def _context() -> deps.AnalysisContext:
    return deps.AnalysisContext(
        engine=_Closable(),
        opponent=object(),
        winprob=object(),
        cache=_Closable(),
        pool=_Closable(),
    )


def test_close_shuts_down_every_owned_resource() -> None:
    context = _context()
    context.close()
    assert context.engine.closed
    assert context.pool.closed
    assert context.cache.closed


def test_context_dependency_reports_unavailable_or_returns_live_context(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(deps, "_CONTEXT", None)
    with pytest.raises(HTTPException) as caught:
        deps.get_analysis_context()
    assert caught.value.status_code == 503

    context = _context()
    monkeypatch.setattr(deps, "_CONTEXT", context)
    assert deps.get_analysis_context() is context
    with context.lock:
        pass


def test_context_runs_cache_operations_on_the_cache_owner_thread(tmp_path: Path) -> None:
    executor = ThreadPoolExecutor(max_workers=1)
    cache = executor.submit(EvalCache, tmp_path / "threaded.sqlite").result()
    context = deps.AnalysisContext(
        engine=None,
        opponent=None,
        winprob=None,
        cache=cache,
        executor=executor,
    )
    params = canonical_params(depth=1)
    context.run(lambda: cache.put("fen", "engine", params, b"payload"))
    assert context.run(lambda: cache.get("fen", "engine", params)) == b"payload"
    assert context.run(threading.get_ident) != threading.get_ident()
    context.close()
