from __future__ import annotations

import threading
from concurrent.futures import ThreadPoolExecutor

from swindlefish.scoring import GameContext
from web.api.services.prefetch import start_prefetch


def _ctx() -> GameContext:
    return GameContext(1500, 1500, 60.0, 60.0, 300.0, 0.0, 10)


def test_prefetch_completes_and_tolerates_a_failed_position() -> None:
    seen: list[str] = []

    def score(context, fen, game_ctx):
        del context, game_ctx
        if fen == "fen-1":
            raise RuntimeError("engine hiccup")
        seen.append(fen)

    requests = [(f"fen-{index}", _ctx()) for index in range(3)]
    with ThreadPoolExecutor(max_workers=1) as executor:
        job = start_prefetch(object(), requests, executor=executor, score=score)
        job.wait()
    assert seen == ["fen-0", "fen-2"]
    assert job.completed == 3
    assert job.done is True


def test_cancel_stops_the_pass_after_the_inflight_position() -> None:
    started = threading.Event()
    release = threading.Event()

    def slow(context, fen, game_ctx):
        del context, fen, game_ctx
        started.set()
        release.wait(timeout=5)

    requests = [(f"fen-{index}", _ctx()) for index in range(50)]
    with ThreadPoolExecutor(max_workers=1) as executor:
        job = start_prefetch(object(), requests, executor=executor, score=slow)
        started.wait(timeout=5)
        job.cancel()
        release.set()
        job.wait()
    assert job.completed < 50
