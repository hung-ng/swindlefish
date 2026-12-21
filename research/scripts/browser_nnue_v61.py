"""Benchmark the actual Stockfish.js worker and its NNUE network in a browser."""

from __future__ import annotations

import argparse
import hashlib
import json
import time
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path

import polars as pl
from sample_v6 import key

ASSETS = Path("app/node_modules/stockfish/src")
NET = "nn-5af11540bbfe.nnue"
DIGEST = "5af11540bbfefcb54e38c5dd000cab4b469dfa7599a1d55be5d2722c20a8929b"
DEFAULT = Path("data/v61/nnue")


def select(frame, n):
    played = frame.filter(~pl.col("flagged") & (pl.col("stm_legal_moves") > 1))
    picks = [key(f"benchmark:{s}:{p}") for s, p in played.select("site", "ply_index").iter_rows()]
    games = [key(f"benchmark:{s}") for s in played["site"]]
    f = played.with_columns(pl.Series("pick", picks), pl.Series("game", games))
    f = f.sort("game", "pick").unique(subset="site", keep="first", maintain_order=True).head(n)
    if len(f) != n:
        raise ValueError("Too few games")
    return f.drop("pick", "game")


def pair(classical, nnue):
    """Allow extra classical games, but no missing states within a paired game."""
    keys = ["site", "ply_index"]
    selected = classical.join(nnue.select("site").unique(), on="site", how="semi")
    if len(selected) != len(nnue):
        raise ValueError("Different number of positions in the paired games")
    aligned = nnue.select(keys).join(
        selected, on=keys, validate="1:1", maintain_order="left", how="left"
    )
    check = ["fen", "flagged", "result"]
    if not aligned.select(check).equals(nnue.select(check)):
        raise ValueError("Different positions or labels")
    return aligned, nnue


def source(args):
    frames = []
    for directory in (args.classical, args.nnue):
        shards = sorted(
            p for p in directory.glob("*.parquet") if not p.name.endswith(".games.parquet")
        )
        f = pl.concat([pl.read_parquet(p) for p in shards], how="vertical_relaxed")
        frames.append(f)
    return pair(*frames)


def jobs(args, frame):
    picked = select(frame, args.count)
    return [
        {"fen": fen, "lines": lines}
        for lines, count in [(1, args.count), (20, args.multi)]
        for fen in picked["fen"][:count]
    ]


def serve(args):
    queue = jobs(args, source(args)[0])
    if hashlib.sha256((ASSETS / NET).read_bytes()).hexdigest() != DIGEST:
        raise ValueError("Wrong NNUE weights")
    engine = "stockfish-nnue-16-single"
    assets = {
        "/": (
            "text/html",
            b"<!doctype html><title>Stockfish 16 evaluator test</title>"
            b"<script src='/test.js' defer></script>",
        ),
        "/test.js": ("application/javascript", Path(__file__).with_suffix(".js").read_bytes()),
        "/jobs": ("application/json", json.dumps(queue).encode()),
        "/" + engine + ".js": ("application/javascript", (ASSETS / (engine + ".js")).read_bytes()),
        "/" + engine + ".wasm": ("application/wasm", (ASSETS / (engine + ".wasm")).read_bytes()),
        "/" + NET: ("application/octet-stream", (ASSETS / NET).read_bytes()),
    }
    args.out.mkdir(parents=True, exist_ok=True)
    dest = args.out / "search.jsonl"
    partial = dest.with_suffix(".partial")
    if dest.exists():
        raise FileExistsError("Select a new --out directory")
    done = False
    count = 0

    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *_):
            pass

        def do_GET(self):
            if self.path not in assets:
                self.send_error(404)
                return
            kind, body = assets[self.path]
            self.send_response(200)
            self.send_header("Content-Type", kind)
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            self.wfile.write(body)

        def do_POST(self):
            nonlocal count, done
            length = int(self.headers.get("Content-Length", "0"))
            port = self.server.server_port
            if (
                self.path != "/record"
                or self.headers.get("Origin")
                not in (f"http://localhost:{port}", f"http://127.0.0.1:{port}")
                or not 1 <= length <= 65536
            ):
                self.send_error(400)
                return
            row = json.loads(self.rfile.read(length))
            self.send_response(204)
            self.end_headers()
            if "error" in row:
                print(row, flush=True)
                done = True
                return
            if "index" in row:
                if row["index"] != count:
                    done = True
                    return
                row.update(queue[count])
                count += 1
                if count % 20 == 0 or count == len(queue):
                    print(count, len(queue), flush=True)
            if row.get("done"):
                done = True
                return
            print(json.dumps(row, allow_nan=False), file=stream, flush=True)

    with HTTPServer(("127.0.0.1", 0), Handler) as server, partial.open("w") as stream:
        server.timeout = 2
        print(f"http://127.0.0.1:{server.server_port}/", flush=True)
        deadline = time.monotonic() + args.timeout
        while not done and time.monotonic() < deadline:
            server.handle_request()
    if not done or count != len(queue):
        raise RuntimeError(f"Incomplete benchmark: {count}/{len(queue)}")
    partial.replace(dest)


def arguments():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--classical", type=Path, default=Path("data/v6/d12-k10-n100-classical"))
    parser.add_argument("--nnue", type=Path, default=Path("data/v6/d12-k10-n100"))
    parser.add_argument("--count", type=int, default=256)
    parser.add_argument("--multi", type=int, default=48)
    parser.add_argument("--timeout", type=int, default=1800)
    parser.add_argument("--out", type=Path, default=DEFAULT)
    args = parser.parse_args()
    if not 0 < args.multi <= args.count:
        parser.error("Require 0 < multi <= count")
    return args


if __name__ == "__main__":
    serve(arguments())
