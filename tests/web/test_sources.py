from __future__ import annotations

import httpx
import pytest

from web.api.services.sources import ChessComSource, LichessSource, get_source

SINGLE_PGN = """[Event "Live Chess"]
[White "alice"]
[Black "bob"]
[Result "1-0"]
[WhiteElo "1500"]
[BlackElo "1490"]
[TimeControl "300"]

1. e4 e5 1-0
"""


@pytest.fixture
def anyio_backend() -> str:
    return "asyncio"


def test_source_selection_and_capabilities() -> None:
    assert get_source("lichess").name == "lichess"
    assert get_source("chess.com").name == "chess.com"
    assert LichessSource().carries_evals is True
    assert ChessComSource().carries_evals is False
    with pytest.raises(ValueError):
        get_source("nonsense")


@pytest.mark.anyio
async def test_lichess_source_parses_streamed_games_and_respects_limit() -> None:
    many = "\n\n".join(SINGLE_PGN for _ in range(3))
    transport = httpx.MockTransport(lambda request: httpx.Response(200, text=many))
    games = await LichessSource(transport=transport).fetch_games("alice", limit=2)
    assert len(games) == 2
    assert games[0].white == "alice"


@pytest.mark.anyio
async def test_chesscom_source_reads_the_newest_archive() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        if str(request.url).endswith("/games/archives"):
            return httpx.Response(200, json={"archives": ["https://example.test/2026/07"]})
        return httpx.Response(200, json={"games": [{"pgn": SINGLE_PGN, "url": "game-1"}]})

    games = await ChessComSource(transport=httpx.MockTransport(handler)).fetch_games(
        "bob", limit=5
    )
    assert len(games) == 1
    assert games[0].black == "bob"
