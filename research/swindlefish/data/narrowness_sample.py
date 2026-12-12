"""Deterministic whole-game sampling with FEN recovery for the narrowness fit."""

from __future__ import annotations

import hashlib
import heapq
import io
import json
import time
from collections.abc import Iterable
from dataclasses import dataclass, field
from pathlib import Path

import chess
import chess.pgn
import polars as pl

from swindlefish.data.extract import (
    _EVAL_RE,
    _base_time_seconds,
    _parse_clock,
    extract_positions,
    parse_headers,
)
from swindlefish.data.stream import iter_games

SAMPLE_SCHEMA = {
    "sample_row_id": pl.Int64,
    "game_id": pl.Int32,
    "eval_cp": pl.Int32,
    "is_mate": pl.Int8,
    "stm_rating": pl.Int16,
    "opp_rating": pl.Int16,
    "stm_clock": pl.Float32,
    "opp_clock": pl.Float32,
    "ply": pl.Int16,
    "base_seconds": pl.Int32,
    "increment": pl.Int16,
    "result": pl.Float32,
    "fen": pl.Utf8,
    "sample_game_rank": pl.UInt64,
    "is_pilot": pl.Boolean,
}


@dataclass(frozen=True, slots=True)
class SampledGame:
    """One eligible game ranked for deterministic whole-game sampling."""

    rank: int
    game_text: str = field(compare=False)
    position_count: int = field(compare=False)


def stable_game_rank(game_text: str, seed: int = 0) -> int:
    """Unsigned 64-bit SHA-256 rank, stable across machines and process order."""
    headers = parse_headers(game_text)
    identity = headers.get("Site")
    if not identity:
        identity = hashlib.sha256(game_text.encode()).hexdigest()
    digest = hashlib.sha256(f"{seed}\0{identity}".encode()).digest()
    return int.from_bytes(digest[:8], "big", signed=False)


def select_rank_prefix(games: Iterable[SampledGame], target_positions: int) -> list[SampledGame]:
    """Lowest-ranked complete games whose cumulative rows first reach target."""
    if target_positions <= 0:
        raise ValueError("target_positions must be positive")
    ordered = sorted(games, key=lambda game: game.rank)
    selected: list[SampledGame] = []
    total = 0
    for game in ordered:
        selected.append(game)
        total += game.position_count
        if total >= target_positions:
            return selected
    raise ValueError(f"only {total:,} eligible positions available for {target_positions:,} target")


def nested_prefix(full_sample: Iterable[SampledGame], target_positions: int) -> list[SampledGame]:
    """Complete-game pilot prefix nested inside an already ranked full sample."""
    return select_rank_prefix(full_sample, target_positions)


def _time_control_parts(time_control: str) -> tuple[int, int]:
    base, separator, increment = time_control.partition("+")
    if not separator:
        raise ValueError(f"unparseable time control {time_control!r}")
    try:
        return int(base), int(increment)
    except ValueError as exc:
        raise ValueError(f"unparseable time control {time_control!r}") from exc


def replay_sampled_game(
    game_text: str,
    game_id: int,
    sample_game_rank: int,
    sample_row_id_start: int = 0,
) -> list[dict[str, object]]:
    """Recover pre-move FENs and assert exact alignment with the fast extractor."""
    records = extract_positions(game_text)
    if not records:
        return []

    game = chess.pgn.read_game(io.StringIO(game_text))
    if game is None or game.errors:
        raise ValueError(f"PGN replay failed: {game.errors if game else 'empty game'}")

    base_seconds, increment = _time_control_parts(records[0].time_control)
    base_clock = _base_time_seconds(records[0].time_control)
    last_clock = {0: base_clock, 1: base_clock}
    board = game.board()
    rows: list[dict[str, object]] = []
    record_index = 0

    previous_eval = False
    for ply, node in enumerate(game.mainline()):
        side = ply % 2
        expected_white = side == 0
        comment = node.comment
        stm_clock = last_clock[side]
        opp_clock = last_clock[1 - side]

        if previous_eval and stm_clock is not None and opp_clock is not None:
            if record_index >= len(records):
                raise ValueError(f"FEN alignment produced an extra record at ply {ply}")
            record = records[record_index]
            if record.ply != ply or board.turn != expected_white:
                raise ValueError(
                    f"FEN alignment mismatch at record {record_index}: "
                    f"record ply={record.ply}, board ply={ply}, turn={board.turn}"
                )
            if record.stm_clock != stm_clock or record.opp_clock != opp_clock:
                raise ValueError(f"clock alignment mismatch at ply {ply}")

            rows.append(
                {
                    "sample_row_id": sample_row_id_start + record_index,
                    "game_id": game_id,
                    "eval_cp": record.eval_scalar,
                    "is_mate": 1 if record.mate_in is not None else 0,
                    "stm_rating": record.stm_rating,
                    "opp_rating": record.opp_rating,
                    "stm_clock": record.stm_clock,
                    "opp_clock": record.opp_clock,
                    "ply": record.ply,
                    "base_seconds": base_seconds,
                    "increment": increment,
                    "result": record.result,
                    "fen": board.fen(),
                    "sample_game_rank": sample_game_rank,
                    "is_pilot": False,
                }
            )
            record_index += 1

        remaining = _parse_clock(comment)
        if remaining is not None:
            last_clock[side] = remaining
        previous_eval = _EVAL_RE.search(comment) is not None
        try:
            board.push(node.move)
        except (AssertionError, ValueError) as exc:
            raise ValueError(f"PGN replay failed at ply {ply}") from exc

    if record_index != len(records):
        raise ValueError(
            f"FEN alignment retained {record_index} rows but extractor produced {len(records)}"
        )
    return rows


def _retain_lowest_ranked(
    retained: list[tuple[int, int, SampledGame]],
    total_positions: int,
    game: SampledGame,
    serial: int,
    target_positions: int,
) -> int:
    """Maintain a bounded max-heap containing the current rank prefix."""
    heapq.heappush(retained, (-game.rank, serial, game))
    total_positions += game.position_count
    while len(retained) > 1:
        largest = retained[0][2]
        if total_positions - largest.position_count < target_positions:
            break
        _neg_rank, _serial, removed = heapq.heappop(retained)
        total_positions -= removed.position_count
    return total_positions


def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for block in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def build_sample(
    source: str,
    source_position_limit: int,
    target_positions: int,
    pilot_positions: int,
    seed: int,
    out_path: Path,
    manifest_path: Path,
) -> dict[str, object]:
    """Stream the production boundary, retain a rank sample, replay, and write it."""
    if not 0 < pilot_positions < target_positions:
        raise ValueError("pilot_positions must be positive and below target_positions")

    retained: list[tuple[int, int, SampledGame]] = []
    retained_positions = 0
    source_positions = 0
    games_seen = 0
    games_eligible = 0
    started = time.monotonic()

    for game_text in iter_games(source):
        games_seen += 1
        records = extract_positions(game_text)
        if not records:
            continue
        games_eligible += 1
        source_positions += len(records)
        game = SampledGame(
            rank=stable_game_rank(game_text, seed),
            game_text=game_text,
            position_count=len(records),
        )
        retained_positions = _retain_lowest_ranked(
            retained,
            retained_positions,
            game,
            games_eligible,
            target_positions,
        )
        if source_positions >= source_position_limit:
            break

    full_games = sorted((entry[2] for entry in retained), key=lambda game: game.rank)
    if sum(game.position_count for game in full_games) < target_positions:
        raise ValueError("source ended before the full sample target was reached")
    pilot_games = nested_prefix(full_games, pilot_positions)
    pilot_ranks = {game.rank for game in pilot_games}

    rows: list[dict[str, object]] = []
    for game_id, game in enumerate(full_games, start=1):
        game_rows = replay_sampled_game(
            game.game_text,
            game_id=game_id,
            sample_game_rank=game.rank,
            sample_row_id_start=len(rows),
        )
        if len(game_rows) != game.position_count:
            raise ValueError(
                f"replay count mismatch for rank {game.rank}: "
                f"{len(game_rows)} != {game.position_count}"
            )
        for row in game_rows:
            row["is_pilot"] = game.rank in pilot_ranks
        rows.extend(game_rows)

    frame = pl.DataFrame(rows, schema=SAMPLE_SCHEMA)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    frame.write_parquet(out_path, compression="zstd")
    manifest: dict[str, object] = {
        "source": source,
        "source_position_limit": source_position_limit,
        "source_positions_seen": source_positions,
        "seed": seed,
        "target_positions": target_positions,
        "actual_positions": frame.height,
        "pilot_target_positions": pilot_positions,
        "actual_pilot_positions": frame.filter(pl.col("is_pilot")).height,
        "games_seen": games_seen,
        "games_eligible": games_eligible,
        "sample_games": len(full_games),
        "pilot_games": len(pilot_games),
        "parquet_sha256": _sha256(out_path),
        "elapsed_seconds": time.monotonic() - started,
    }
    manifest_path.parent.mkdir(parents=True, exist_ok=True)
    manifest_path.write_text(json.dumps(manifest, indent=2) + "\n")
    return manifest
