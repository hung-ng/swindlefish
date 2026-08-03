"""External game sources and their evaluation-annotation capabilities."""

from __future__ import annotations

import re
from typing import Protocol, runtime_checkable

import httpx

from web.api.services.games import ParsedGame, parse_pgn

CHESSCOM_API = "https://api.chess.com/pub"
LICHESS_API = "https://lichess.org/api"
USER_AGENT = "swindlefish-research/0.1 (local research tool)"
_TIMEOUT = httpx.Timeout(30.0)
_PGN_START = re.compile(r"(?m)(?=^\[Event\s)")


@runtime_checkable
class GameSource(Protocol):
    """A provider of human games as parsed PGN."""

    name: str
    carries_evals: bool

    async def fetch_games(self, username: str, *, limit: int) -> list[ParsedGame]: ...


def _split_pgns(text: str) -> list[str]:
    return [chunk.strip() for chunk in _PGN_START.split(text.strip()) if chunk.strip()]


class LichessSource:
    """Lichess games, which may carry evaluations as well as clocks."""

    name = "lichess"
    carries_evals = True

    def __init__(self, transport: httpx.AsyncBaseTransport | None = None) -> None:
        self._transport = transport

    async def fetch_games(self, username: str, *, limit: int) -> list[ParsedGame]:
        params = {"max": str(limit), "clocks": "true", "evals": "true"}
        async with httpx.AsyncClient(
            transport=self._transport,
            timeout=_TIMEOUT,
            headers={"Accept": "application/x-chess-pgn", "User-Agent": USER_AGENT},
        ) as client:
            response = await client.get(f"{LICHESS_API}/games/user/{username}", params=params)
            response.raise_for_status()

        games: list[ParsedGame] = []
        for index, chunk in enumerate(_split_pgns(response.text)):
            if len(games) >= limit:
                break
            parsed = parse_pgn(chunk, f"lichess-{username}-{index}")
            if parsed is not None:
                games.append(parsed)
        return games


class ChessComSource:
    """chess.com games, whose PGNs carry clocks but not evaluations."""

    name = "chess.com"
    carries_evals = False

    def __init__(self, transport: httpx.AsyncBaseTransport | None = None) -> None:
        self._transport = transport

    async def fetch_games(self, username: str, *, limit: int) -> list[ParsedGame]:
        async with httpx.AsyncClient(
            transport=self._transport,
            timeout=_TIMEOUT,
            headers={"User-Agent": USER_AGENT},
        ) as client:
            response = await client.get(f"{CHESSCOM_API}/player/{username}/games/archives")
            response.raise_for_status()
            archives = response.json().get("archives", [])

            games: list[ParsedGame] = []
            for archive_url in reversed(archives):
                if len(games) >= limit:
                    break
                month = await client.get(archive_url)
                month.raise_for_status()
                for entry in reversed(month.json().get("games", [])):
                    if len(games) >= limit:
                        break
                    pgn = entry.get("pgn")
                    if not pgn:
                        continue
                    source_id = str(entry.get("url", "")).rstrip("/").rsplit("/", 1)[-1]
                    game_id = f"chesscom-{source_id or f'{username}-{len(games)}'}"
                    parsed = parse_pgn(pgn, game_id)
                    if parsed is not None:
                        games.append(parsed)
        return games


_SOURCES: dict[str, type[LichessSource] | type[ChessComSource]] = {
    "lichess": LichessSource,
    "chess.com": ChessComSource,
}


def get_source(name: str) -> GameSource:
    """Return the named source or reject unknown providers."""
    factory = _SOURCES.get(name)
    if factory is None:
        raise ValueError(f"unknown source {name!r}; have {sorted(_SOURCES)}")
    return factory()
