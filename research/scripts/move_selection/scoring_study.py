"""Command-line options and sample loading for the move ranking studies."""

import argparse
from pathlib import Path

import polars as pl

from swindlefish.engines.stockfish import DEFAULT_DEPTH, DEFAULT_MULTIPV
from swindlefish.opponent import DEFAULT_TOP_K
from swindlefish.validation import limit_per_group, select


def add_scoring_arguments(
    parser: argparse.ArgumentParser, *, regime: str, data: str = "data/swindles.parquet"
) -> None:
    parser.add_argument("--data", default=data)
    parser.add_argument("--regime", choices=("primary", "secondary"), default=regime)
    parser.add_argument("--multipv", type=int, default=DEFAULT_MULTIPV)
    parser.add_argument("--top-k", type=int, default=DEFAULT_TOP_K)
    parser.add_argument("--depth", type=int, default=DEFAULT_DEPTH)
    parser.add_argument("--limit", type=int, help="maximum rows per group")
    parser.add_argument("--fit", default="data/temperature_fit.json")


def _read_sample(path: str, script: str) -> pl.DataFrame:
    if not Path(path).exists():
        raise SystemExit(
            f"{path} not found. For sampling options, run\n"
            f"  uv run python research/scripts/{script} --help"
        )
    return pl.read_parquet(path)


def load_moves(path: str) -> pl.DataFrame:
    return _read_sample(path, "extract_moves.py")


def load_timed_moves(path: str, limit: int) -> pl.DataFrame:
    """Exclude correspondence games before limiting the sample for the temperature fit."""
    moves = load_moves(path).filter(pl.col("base_seconds") > 0)
    return moves.head(limit) if limit else moves


def _swindles(path: str) -> pl.DataFrame:
    return _read_sample(path, "move_selection/sample_swindles.py")


def load_escapes(args: argparse.Namespace) -> pl.DataFrame:
    return _swindles(args.data).filter(pl.col("group") == "escape").head(args.limit)


def load_sample(args: argparse.Namespace) -> pl.DataFrame:
    sample = _swindles(args.data)
    frame = limit_per_group(select(sample, args.regime), args.limit)
    if frame.is_empty():
        raise SystemExit(f"no positions match the {args.regime} regime")
    return frame
