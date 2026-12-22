"""Extract the deterministic nested FEN sample for the fitted-`k` experiment."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from swindlefish.data.narrowness_sample import build_sample

DEFAULT_SOURCE = "https://database.lichess.org/standard/lichess_db_standard_rated_2025-01.pgn.zst"


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source", default=DEFAULT_SOURCE)
    parser.add_argument("--source-position-limit", type=int, default=4_000_000)
    parser.add_argument("--target-positions", type=int, default=500_000)
    parser.add_argument("--pilot-positions", type=int, default=100_000)
    parser.add_argument("--seed", type=int, default=0)
    parser.add_argument("--out", type=Path, default=Path("data/narrowness_sample.parquet"))
    parser.add_argument(
        "--manifest",
        type=Path,
        default=Path("data/narrowness_sample_manifest.json"),
    )
    args = parser.parse_args()

    if "2025-01" not in args.source:
        parser.error("the matched experiment requires the January 2025 fitting source")

    print(f"streaming matched corpus from {args.source}", file=sys.stderr)
    manifest = build_sample(
        source=args.source,
        source_position_limit=args.source_position_limit,
        target_positions=args.target_positions,
        pilot_positions=args.pilot_positions,
        seed=args.seed,
        out_path=args.out,
        manifest_path=args.manifest,
    )
    print(json.dumps(manifest, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
