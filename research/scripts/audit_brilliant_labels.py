"""Run the preregistered fixed-corpus audit for the Brilliant move label.

The corpus, thresholds, search settings, and sampling seed are intentionally not
CLI options. Changing one creates a different experiment rather than a rerun.
"""

from __future__ import annotations

import argparse
import atexit
import hashlib
import heapq
import io
import json
import multiprocessing
import sys
import time
from dataclasses import asdict, dataclass
from pathlib import Path

import chess
import chess.pgn

from swindlefish.brilliant import (
    BrilliantAuditConfig,
    BrilliantAuditReport,
    evaluate_gate,
)
from swindlefish.cache import EvalCache
from swindlefish.data.extract import _parse_clock, parse_headers
from swindlefish.data.narrowness_sample import stable_game_rank
from swindlefish.data.stream import iter_games
from swindlefish.engines.stockfish import Score, StockfishEngine
from swindlefish.winprob.model import FittedWinProb

DEFAULT_SOURCE = "https://database.lichess.org/standard/lichess_db_standard_rated_2025-07.pgn.zst"
PIECE_VALUES = {
    chess.PAWN: 1,
    chess.KNIGHT: 3,
    chess.BISHOP: 3,
    chess.ROOK: 5,
    chess.QUEEN: 9,
}


@dataclass(frozen=True, slots=True)
class AuditMove:
    game_rank: int
    ply: int
    fen_before: str
    actual_uci: str
    fen_after: str
    white_rating: int
    black_rating: int
    white_clock: float
    black_clock: float
    base_seconds: int
    increment: int
    mover_is_white: bool


@dataclass(frozen=True, slots=True)
class ProductFlag:
    move: AuditMove
    score_before: float
    score_after: float
    cost: float
    concession: int


@dataclass(frozen=True, slots=True)
class ValidationResult:
    flag: ProductFlag
    deeper_cost: float
    concession: int
    validated: bool


_ENGINE: StockfishEngine | None = None
_CACHE: EvalCache | None = None
_MODEL: FittedWinProb | None = None
_CONFIG = BrilliantAuditConfig()


def _time_control(value: str) -> tuple[int, int] | None:
    base, separator, increment = value.partition("+")
    if not separator:
        return None
    try:
        parsed = int(base), int(increment)
    except ValueError:
        return None
    if parsed[0] <= 0 or parsed[1] < 0:
        return None
    return parsed


def replay_eligible_game(game_text: str, rank: int) -> list[AuditMove]:
    """Return every legal main-line ply with ratings and both pre-move clocks."""
    headers = parse_headers(game_text)
    if headers.get("Variant", "Standard") != "Standard":
        return []
    try:
        white_rating = int(headers["WhiteElo"])
        black_rating = int(headers["BlackElo"])
    except (KeyError, ValueError):
        return []
    control = _time_control(headers.get("TimeControl", ""))
    if control is None:
        return []
    base_seconds, declared_increment = control

    # Mirror the browser parser: a berserking side starts with half the base and
    # receives no increment. If either side berserked, the game's single public
    # increment field is zero rather than presenting the header's value as true
    # for both players.
    white_berserk = headers.get("WhiteBerserk") == "true"
    black_berserk = headers.get("BlackBerserk") == "true"
    increment = 0 if white_berserk or black_berserk else declared_increment

    game = chess.pgn.read_game(io.StringIO(game_text))
    if game is None or game.errors:
        return []
    board = game.board()
    clocks = {
        chess.WHITE: float(base_seconds / 2 if white_berserk else base_seconds),
        chess.BLACK: float(base_seconds / 2 if black_berserk else base_seconds),
    }
    rows: list[AuditMove] = []

    try:
        for ply, node in enumerate(game.mainline(), start=1):
            mover = board.turn
            fen_before = board.fen()
            actual_uci = node.move.uci()
            board.push(node.move)
            rows.append(
                AuditMove(
                    game_rank=rank,
                    ply=ply,
                    fen_before=fen_before,
                    actual_uci=actual_uci,
                    fen_after=board.fen(),
                    white_rating=white_rating,
                    black_rating=black_rating,
                    white_clock=clocks[chess.WHITE],
                    black_clock=clocks[chess.BLACK],
                    base_seconds=base_seconds,
                    increment=increment,
                    mover_is_white=mover == chess.WHITE,
                )
            )
            remaining = _parse_clock(node.comment)
            if remaining is not None:
                clocks[mover] = remaining
    except (AssertionError, ValueError):
        return []
    return rows


def sample_corpus(source: str, config: BrilliantAuditConfig) -> list[AuditMove]:
    """Retain the lowest-ranked complete games in the fixed source window."""
    games: list[tuple[int, int, list[AuditMove]]] = []
    retained = 0
    source_eligible = 0
    seen = 0
    eligible_games = 0
    started = time.monotonic()
    for game_text in iter_games(source):
        seen += 1
        rank = stable_game_rank(game_text, config.seed)
        rows = replay_eligible_game(game_text, rank)
        if not rows:
            continue
        eligible_games += 1
        source_eligible += len(rows)
        heapq.heappush(games, (-rank, seen, rows))
        retained += len(rows)
        while len(games) > 1:
            largest_rows = games[0][2]
            if retained - len(largest_rows) < config.corpus_moves:
                break
            _negative_rank, _serial, removed = heapq.heappop(games)
            retained -= len(removed)
        if eligible_games % 1_000 == 0:
            elapsed = max(time.monotonic() - started, 1e-9)
            print(
                f"  retained {retained:,} plies from {seen:,} games; "
                f"scanned {source_eligible:,} ({source_eligible / elapsed:,.0f} plies/s)",
                file=sys.stderr,
            )
        if source_eligible >= config.source_positions:
            break

    if source_eligible < config.source_positions:
        raise RuntimeError(
            f"source ended after scanning {source_eligible:,} eligible plies; "
            f"the preregistered audit needs {config.source_positions:,}"
        )

    if retained < config.corpus_moves:
        raise RuntimeError(
            f"source ended with {retained:,} eligible plies; "
            f"the preregistered audit needs {config.corpus_moves:,}"
        )

    selected: list[AuditMove] = []
    for _negative_rank, _serial, rows in sorted(games, key=lambda item: -item[0]):
        selected.extend(rows)
        if len(selected) >= config.corpus_moves:
            break
    return selected


def require_engine_identity(engine_command: str) -> str:
    """Probe the configured native engine and pin this audit to Stockfish 18."""
    with StockfishEngine(engine_command) as engine:
        identity = engine.identity
    if not identity.startswith("Stockfish 18"):
        raise RuntimeError(
            f"refusing audit: expected Stockfish 18, but {engine_command!r} reported {identity!r}"
        )
    return identity


def _model_identity(model_path: Path, goldens_path: Path) -> str:
    if not model_path.exists():
        raise RuntimeError(
            f"refusing audit: {model_path} is missing; regenerate the fitted model first"
        )
    fit = json.loads(model_path.read_text())
    goldens = json.loads(goldens_path.read_text())
    if fit.get("coefficients") != goldens.get("coefficients") or fit.get(
        "intercept"
    ) != goldens.get("intercept"):
        raise RuntimeError(
            "refusing audit: data/winprob_fit.json does not match the browser model goldens"
        )
    identity = {
        "coefficients": fit["coefficients"],
        "feature_names": fit["feature_names"],
        "intercept": fit["intercept"],
    }
    return hashlib.sha256(
        json.dumps(identity, sort_keys=True, separators=(",", ":")).encode()
    ).hexdigest()


def _input_identity(moves: list[AuditMove]) -> str:
    digest = hashlib.sha256()
    for move in moves:
        digest.update(json.dumps(asdict(move), sort_keys=True, separators=(",", ":")).encode())
        digest.update(b"\n")
    return digest.hexdigest()


def _worker_init(engine_command: str, cache_path: str, model_path: str) -> None:
    global _CACHE, _ENGINE, _MODEL
    _CACHE = EvalCache(cache_path)
    _ENGINE = StockfishEngine(engine_command, cache=_CACHE)
    _MODEL = FittedWinProb.load(model_path)

    def close() -> None:
        if _ENGINE is not None:
            _ENGINE.close()
        if _CACHE is not None:
            _CACHE.close()

    atexit.register(close)


def _material_advantage(board: chess.Board) -> int:
    return sum(
        value * (len(board.pieces(kind, chess.WHITE)) - len(board.pieces(kind, chess.BLACK)))
        for kind, value in PIECE_VALUES.items()
    )


def accepted_sacrifice_pawns(
    fen_before: str,
    actual_uci: str,
    pv: tuple[chess.Move, ...],
) -> int | None:
    """Match the browser's material delta after the move and accepted reply."""
    if len(pv) < 2 or pv[0].uci() != actual_uci:
        return None
    board = chess.Board(fen_before)
    mover = board.turn
    before = _material_advantage(board)
    try:
        board.push(pv[0])
        board.push(pv[1])
    except (AssertionError, ValueError):
        return None
    after = _material_advantage(board)
    mover_delta = after - before if mover == chess.WHITE else before - after
    return max(0, -mover_delta)


def maximum_reply_concession_pawns(fen_before: str, actual_uci: str) -> int:
    """Upper bound the concession over every legal reply, without an engine."""
    board = chess.Board(fen_before)
    mover = board.turn
    before = _material_advantage(board)
    try:
        board.push_uci(actual_uci)
    except (AssertionError, ValueError):
        return 0

    maximum = 0
    for reply in list(board.legal_moves):
        board.push(reply)
        after = _material_advantage(board)
        board.pop()
        mover_delta = after - before if mover == chess.WHITE else before - after
        maximum = max(maximum, max(0, -mover_delta))
    return maximum


def _score(
    row: AuditMove,
    eval_score: Score,
    fen: str,
    side: chess.Color,
) -> float:
    assert _MODEL is not None
    mover_white = row.mover_is_white
    raw = _MODEL.predict(
        eval_score.scalar,
        row.white_rating if mover_white else row.black_rating,
        row.black_rating if mover_white else row.white_rating,
        row.white_clock if mover_white else row.black_clock,
        row.black_clock if mover_white else row.white_clock,
        row.ply,
        f"{row.base_seconds}+{row.increment}",
        is_mate=eval_score.mate is not None,
    )
    board = chess.Board(fen)
    opponent = not side
    lower = 0.0 if not board.has_insufficient_material(opponent) else 0.5
    upper = 1.0 if not board.has_insufficient_material(side) else 0.5
    return min(upper, max(lower, raw))


def _terminal_score(board: chess.Board) -> Score:
    outcome = board.outcome()
    if outcome is None or outcome.winner is None:
        return Score.from_cp(0)
    return Score.from_mate(1 if outcome.winner == board.turn else -1)


def _product_flag(row: AuditMove) -> ProductFlag | None:
    assert _ENGINE is not None
    # The product condition needs an accepted engine reply that leaves at least
    # two pawn points behind. If no legal reply can do that, the move is provably
    # ineligible and its engine ranking cannot change the answer.
    if maximum_reply_concession_pawns(row.fen_before, row.actual_uci) < 2:
        return None
    board = chess.Board(row.fen_before)
    lines = _ENGINE.candidate_lines(
        board,
        multipv=_CONFIG.product_multipv,
        depth=_CONFIG.product_depth,
    )
    if not lines:
        return None
    actual = next((line for line in lines if line.move.uci() == row.actual_uci), None)
    if actual is None:
        return None

    mover = board.turn
    concession = accepted_sacrifice_pawns(row.fen_before, row.actual_uci, actual.pv)
    if concession is None or concession < 2:
        return None
    score_before = _score(row, lines[0].score, row.fen_before, mover)
    if score_before >= 0.90:
        return None
    child = chess.Board(row.fen_after)
    if child.is_game_over():
        child_score = _terminal_score(child)
    else:
        child_lines = _ENGINE.candidate_lines(child, multipv=1, depth=_CONFIG.product_depth)
        child_score = child_lines[0].score if child_lines else Score.from_cp(0)
    score_after = _score(row, child_score.negate(), row.fen_after, mover)
    cost = max(0.0, score_before - score_after)
    if cost <= 0.02 and score_after >= 0.35:
        return ProductFlag(
            move=row,
            score_before=score_before,
            score_after=score_after,
            cost=cost,
            concession=concession,
        )
    return None


def _flag_rank(flag: ProductFlag, seed: int) -> int:
    identity = f"{seed}\0{flag.move.game_rank}\0{flag.move.ply}"
    return int.from_bytes(hashlib.sha256(identity.encode()).digest()[:8], "big")


def _validate_flag(flag: ProductFlag) -> ValidationResult:
    assert _ENGINE is not None
    row = flag.move
    board = chess.Board(row.fen_before)
    best = _ENGINE.candidate_lines(board, multipv=1, depth=_CONFIG.validation_depth)
    actual = _ENGINE.principal_variation(
        board,
        chess.Move.from_uci(row.actual_uci),
        depth=_CONFIG.validation_depth,
    )
    if not best or actual is None:
        return ValidationResult(flag=flag, deeper_cost=1.0, concession=0, validated=False)
    side = board.turn
    best_score = _score(row, best[0].score, row.fen_before, side)
    actual_score = _score(row, actual.score, row.fen_before, side)
    deeper_cost = max(0.0, best_score - actual_score)
    concession = accepted_sacrifice_pawns(row.fen_before, row.actual_uci, actual.pv) or 0
    return ValidationResult(
        flag=flag,
        deeper_cost=deeper_cost,
        concession=concession,
        validated=deeper_cost <= 0.02 and concession >= 2,
    )


def _run_pool(
    function,
    values: list,
    workers: int,
    initargs: tuple[str, str, str],
    label: str,
) -> list:
    results = []
    started = time.monotonic()
    context = multiprocessing.get_context("spawn")
    with context.Pool(workers, initializer=_worker_init, initargs=initargs) as pool:
        for done, result in enumerate(pool.imap_unordered(function, values, chunksize=1), start=1):
            results.append(result)
            if done % 100 == 0 or done == len(values):
                elapsed = max(time.monotonic() - started, 1e-9)
                print(
                    f"  {label}: {done:,}/{len(values):,} ({done / elapsed:.2f}/s)",
                    file=sys.stderr,
                )
    return results


def _write_typescript(
    path: Path,
    report: BrilliantAuditReport,
    report_sha256: str,
) -> None:
    gate = report.gate
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(
        "/** Generated by the preregistered Brilliant audit. Do not edit by hand. */\n"
        f"export const BRILLIANT_ENABLED = {str(gate.enabled).lower()};\n\n"
        "export const BRILLIANT_AUDIT = {\n"
        "  auditValid: true,\n"
        "  invalidationReason: null,\n"
        f'  corpus: "lichess-{report.config.source_month}",\n'
        f"  corpusMoves: {report.total_moves},\n"
        f"  flagged: {report.flagged},\n"
        f"  validated: {report.validated},\n"
        f"  frequency: {gate.frequency!r},\n"
        f"  precision: {gate.precision!r},\n"
        f"  frequencyPassed: {str(gate.frequency_passed).lower()},\n"
        f"  precisionPassed: {str(gate.precision_passed).lower()},\n"
        f'  precisionStatus: "{gate.precision_status}",\n'
        f'  reportSha256: "{report_sha256}",\n'
        "} as const;\n"
    )


def run(args: argparse.Namespace) -> BrilliantAuditReport:
    config = BrilliantAuditConfig()
    if config.source_month not in args.source:
        raise RuntimeError(
            f"refusing audit: source must identify the preregistered month {config.source_month}"
        )
    model_path = Path(args.model)
    model_sha256 = _model_identity(model_path, Path(args.app_goldens))
    engine_identity = require_engine_identity(args.engine)
    moves = sample_corpus(args.source, config)
    input_sha256 = _input_identity(moves)
    print(f"searching {len(moves):,} eligible plies", file=sys.stderr)

    initargs = (args.engine, args.cache, str(model_path))
    searched = _run_pool(_product_flag, moves, args.workers, initargs, "product search")
    flags = [flag for flag in searched if flag is not None]
    sampled = sorted(flags, key=lambda flag: _flag_rank(flag, config.seed))[: config.flag_sample]
    validations = (
        _run_pool(
            _validate_flag,
            sampled,
            args.workers,
            initargs,
            "validation search",
        )
        if sampled
        else []
    )
    validated = sum(result.validated for result in validations)
    gate = evaluate_gate(len(moves), len(flags), validated, config)
    report = BrilliantAuditReport(
        source=args.source,
        input_sha256=input_sha256,
        model_sha256=model_sha256,
        engine_identity=(
            f"{engine_identity}/product-d{config.product_depth}-mpv{config.product_multipv}/"
            f"validation-d{config.validation_depth}"
        ),
        config=config,
        total_moves=len(moves),
        flagged=len(flags),
        validation_sample=len(sampled),
        validated=validated,
        gate=gate,
    )

    payload = report.to_dict()
    payload["sampled_flags"] = [
        {
            **asdict(result.flag),
            "deeper_cost": result.deeper_cost,
            "validation_concession": result.concession,
            "validated": result.validated,
        }
        for result in sorted(validations, key=lambda item: _flag_rank(item.flag, config.seed))
    ]
    report_path = Path(args.report)
    report_path.parent.mkdir(parents=True, exist_ok=True)
    report_bytes = (json.dumps(payload, indent=2, sort_keys=True) + "\n").encode()
    report_path.write_bytes(report_bytes)
    report_sha256 = hashlib.sha256(report_bytes).hexdigest()
    _write_typescript(Path(args.typescript_out), report, report_sha256)
    return report


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--source",
        default=DEFAULT_SOURCE,
        help="2025-07 Lichess .pgn.zst URL or path",
    )
    parser.add_argument("--engine", default="stockfish", help="Stockfish executable")
    parser.add_argument("--workers", type=int, default=6)
    parser.add_argument("--cache", default="data/brilliant_eval_cache.sqlite")
    parser.add_argument("--model", default="data/winprob_fit.json")
    parser.add_argument("--app-goldens", default="app/src/model/fixtures/goldens.json")
    parser.add_argument("--report", default="data/brilliant_audit_report.json")
    parser.add_argument("--typescript-out", default="app/src/review/brilliantGate.ts")
    args = parser.parse_args()
    if args.workers <= 0:
        parser.error("--workers must be positive")

    report = run(args)
    print(json.dumps(report.to_dict(), indent=2, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
