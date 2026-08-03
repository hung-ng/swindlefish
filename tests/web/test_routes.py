from __future__ import annotations

import pytest
from fastapi.testclient import TestClient

import web.api.deps as deps
import web.api.routes.import_ as import_routes
from web.api.main import app

PGN = """[Event "Rated blitz game"]
[White "alice"]
[Black "bob"]
[Result "1-0"]
[WhiteElo "1520"]
[BlackElo "1495"]
[TimeControl "300+0"]

1. e4 { [%clk 0:05:00] } e5 { [%clk 0:04:58] } 1-0
"""


@pytest.fixture
def client(monkeypatch: pytest.MonkeyPatch) -> TestClient:
    import_routes.GAME_STORE.clear()

    class FakeSource:
        carries_evals = True

        async def fetch_games(self, username: str, *, limit: int):
            del username, limit
            from web.api.services.games import parse_pgn

            game = parse_pgn(PGN, "test-game")
            assert game is not None
            return [game]

    monkeypatch.setattr(import_routes, "get_source", lambda name: FakeSource())
    monkeypatch.setattr(deps, "_CONTEXT", None)
    return TestClient(app)


def _import(client: TestClient) -> None:
    response = client.post(
        "/api/import", json={"source": "lichess", "username": "alice", "limit": 5}
    )
    assert response.status_code == 200


def test_import_detail_and_engine_free_baselines(client: TestClient) -> None:
    _import(client)
    summary = client.post(
        "/api/import", json={"source": "lichess", "username": "alice", "limit": 5}
    ).json()["games"][0]
    assert summary["white"] == "alice"
    assert summary["source_carries_evals"] is True
    assert "entered_scramble" in summary

    detail = client.get("/api/games/test-game")
    assert detail.status_code == 200
    assert len(detail.json()["positions"]) >= 2

    baselines = client.get("/api/games/test-game/positions/1/baselines")
    assert baselines.status_code == 200
    assert "clock_advantage" in {item["key"] for item in baselines.json()["baselines"]}


def test_route_errors_are_explicit(client: TestClient, monkeypatch: pytest.MonkeyPatch) -> None:
    assert client.get("/api/games/missing").status_code == 404
    _import(client)
    assert client.get("/api/games/test-game/positions/999/baselines").status_code == 404

    def unknown(name: str):
        raise ValueError(f"unknown source {name}")

    monkeypatch.setattr(import_routes, "get_source", unknown)
    assert (
        client.post("/api/import", json={"source": "nope", "username": "a", "limit": 1}).status_code
        == 400
    )


def test_analysis_without_engines_is_503(client: TestClient) -> None:
    response = client.post(
        "/api/analysis",
        json={
            "fen": "rnbqkbnr/pppppppp/8/8/8/8/PPPPPPPP/RNBQKBNR w KQkq - 0 1",
            "stm_rating": 1500,
            "opp_rating": 1500,
            "stm_clock": 60.0,
            "opp_clock": 60.0,
            "base_seconds": 300.0,
            "increment": 0.0,
            "ply": 0,
        },
    )
    assert response.status_code == 503
    assert "stockfish" in response.json()["detail"].lower()


def test_health_and_runs_listing(client: TestClient) -> None:
    assert client.get("/api/health").json() == {"status": "ok"}
    assert client.get("/api/runs").status_code == 200
