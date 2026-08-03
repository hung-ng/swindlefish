from __future__ import annotations

import pytest
from fastapi.testclient import TestClient

import web.api.routes.games as games_routes
import web.api.routes.import_ as import_routes
from web.api.main import app
from web.api.services.games import parse_pgn

PGN = """[Event "Rated blitz game"]
[White "alice"]
[Black "bob"]
[Result "1-0"]
[WhiteElo "1500"]
[BlackElo "1500"]
[TimeControl "300+0"]

1. e4 e5 2. Nf3 1-0
"""


@pytest.fixture
def client() -> TestClient:
    import_routes.GAME_STORE.clear()
    game = parse_pgn(PGN, "g")
    assert game is not None
    import_routes.GAME_STORE["g"] = game
    return TestClient(app)


def test_prefetch_without_engines_reports_503(client: TestClient) -> None:
    assert client.post("/api/games/g/prefetch", json={"from_ply": 0}).status_code == 503


def test_prefetch_schedules_remaining_positions(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    scheduled: dict[str, int] = {}

    class FakeJob:
        def cancel(self) -> None:
            pass

    def fake_start(context, requests, *, executor):
        del context, executor
        scheduled["count"] = len(requests)
        return FakeJob()

    monkeypatch.setattr(games_routes, "start_prefetch", fake_start)
    monkeypatch.setattr(games_routes, "get_context_or_none", lambda: object())
    response = client.post("/api/games/g/prefetch", json={"from_ply": 1})
    assert response.status_code == 200
    assert response.json()["scheduled"] == scheduled["count"]


def test_unknown_game_is_404_when_engines_exist(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(games_routes, "get_context_or_none", lambda: object())
    assert client.post("/api/games/missing/prefetch", json={"from_ply": 0}).status_code == 404


def test_an_empty_pass_cancels_the_active_job(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    class ExistingJob:
        cancelled = False

        def cancel(self) -> None:
            self.cancelled = True

    existing = ExistingJob()
    scheduled: list[int] = []

    def fake_start(context, requests, *, executor):
        del context, executor
        scheduled.append(len(requests))
        return ExistingJob()

    monkeypatch.setattr(games_routes, "_ACTIVE_JOB", existing)
    monkeypatch.setattr(games_routes, "start_prefetch", fake_start)
    monkeypatch.setattr(games_routes, "get_context_or_none", lambda: object())
    response = client.post("/api/games/g/prefetch", json={"from_ply": 999})
    assert response.json() == {"scheduled": 0}
    assert existing.cancelled is True
    assert scheduled == [0]
