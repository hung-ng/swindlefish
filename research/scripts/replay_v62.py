"""Serve an isolated, resumable browser replay of complete games on loopback."""

from __future__ import annotations

import argparse
import hashlib
import json
import mimetypes
import re
import time
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path

from rows_v6 import parse
from sample_v6 import WINDOWS, key, read
from sample_v61 import MONTH
from sample_v61 import ROOT as SOURCE

ROOT = Path("data/v62")
START = 500
HEADERS = {
    "Event",
    "Result",
    "WhiteElo",
    "BlackElo",
    "TimeControl",
    "Termination",
    "WhiteBerserk",
    "BlackBerserk",
}


def strip_names(text, index):
    head, body = text.split("\n\n", 1)
    tags = [line for line in head.splitlines() if line.split(" ")[0].lstrip("[") in HEADERS]
    tags += ['[White "White"]', '[Black "Black"]', f'[Site "https://lichess.org/{index:08d}"]']
    return "\n".join(tags) + "\n\n" + body


def sample(count, offset=0, *, source=SOURCE, month=MONTH):
    if count < 1 or offset < 0 or offset + count > 750:
        raise ValueError("Outside the reserved replay sample")
    games = []
    for i in range(WINDOWS):
        raw = read(source / "windows" / f"{month}-{i}.zst")
        valid = 0
        for text in raw:
            game = parse(text)
            if game is None:
                continue
            valid += 1
            j = valid - START - offset - 1
            if j < 0:
                continue
            if j >= count:
                break
            index = (offset + j) * WINDOWS + i
            games.append(
                dict(
                    id=f"{index:04d}",
                    site=game["site"],
                    window=i,
                    pgn=strip_names(text, index),
                    white=bool(key("review:" + game["site"])[0] % 2),
                    plies=len(game["moves"]),
                    tagged=game["tagged"],
                    result=game["white_score"],
                )
            )
    if len(games) != WINDOWS * count or len({g["site"] for g in games}) != len(games):
        raise ValueError("Sample incomplete or repeated")
    return sorted(games, key=lambda g: g["id"])


def public(job):
    return {k: job[k] for k in ("id", "pgn", "white", "plies")}


def build_id(folder):
    return hashlib.sha256(
        b"".join(p.read_bytes() for p in sorted(folder.rglob("*")) if p.is_file())
    ).hexdigest()


def serve(
    mode,
    count,
    offset,
    size,
    lanes,
    run,
    timeout,
    policy=None,
    *,
    root=ROOT,
    recorded=None,
    verify_count=0,
):
    if not 1 <= lanes <= size <= 10 or not re.fullmatch("[a-z0-9-]+", run):
        raise ValueError("Invalid run settings")
    if policy and run in ("classical", "nnue"):
        raise ValueError("Use a separate directory for cached reviews")
    folder = root / ("build-" + mode + ("-" + policy if policy else ""))
    out = root / run
    out.mkdir(exist_ok=True, parents=True)
    games = sample(count, offset)
    manifest = dict(
        mode=mode,
        per_window=count,
        offset=offset,
        size=size,
        lanes=lanes,
        build=build_id(folder),
        sample=hashlib.sha256(json.dumps(games).encode()).hexdigest(),
    )
    if recorded:
        manifest.update(policy=policy, source=recorded.digest, verify_count=verify_count)
    elif policy:
        origin = json.loads((root / mode / "manifest.json").read_text())
        if any(manifest[k] != origin[k] for k in ("sample", "mode")):
            raise ValueError("Replay data changed")
        manifest.update(policy=policy, source=origin["build"])
    file = out / "manifest.json"
    if file.exists() and json.loads(file.read_text()) != manifest:
        raise ValueError("Different sample or browser bundle")
    file.write_text(json.dumps(manifest))
    pending = {g["id"]: public(g) for g in games if not (out / (g["id"] + ".json")).exists()}
    print(
        len(games), sum(g["plies"] for g in games), "plies", len(pending), "remaining", flush=True
    )
    if not pending:
        return
    jobs = json.dumps(
        dict(
            games=list(pending.values()),
            size=size,
            lanes=lanes,
            nnue=mode != "classical",
            verify=[g["id"] for g in games[:verify_count] if g["id"] in pending],
        )
    ).encode()
    files = {"/" + p.relative_to(folder).as_posix(): p for p in folder.rglob("*") if p.is_file()}
    done = False
    failure = None
    started = time.monotonic()

    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *args):
            pass

        def do_GET(self):
            if self.path == "/jobs":
                body, kind = jobs, "application/json"
            elif policy and re.fullmatch(r"/source/[0-9]{4}", self.path):
                ident = self.path.split("/")[-1]
                if ident not in pending:
                    self.send_error(404)
                    return
                source = root / mode / (ident + ".json")
                data = (
                    recorded(ident)
                    if recorded
                    else (source.read_bytes() if source.exists() else None)
                )
                if data is None:
                    self.send_response(202)
                    self.send_header("Cache-Control", "no-store")
                    self.end_headers()
                    return
                body, kind = data, "application/json"
            elif self.path in files:
                path = files[self.path]
                body, kind = (
                    path.read_bytes(),
                    mimetypes.guess_type(path)[0] or "application/octet-stream",
                )
            else:
                self.send_error(404)
                return
            self.send_response(200)
            self.send_header("Content-Type", kind)
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            self.wfile.write(body)

        def do_POST(self):
            nonlocal done, failure
            port = self.server.server_port
            length = int(self.headers.get("Content-Length", "0"))
            if (
                self.path != "/record"
                or self.headers.get("Origin")
                not in (f"http://localhost:{port}", f"http://127.0.0.1:{port}")
                or not 0 < length < 4_000_000
            ):
                self.send_error(400)
                return
            row = json.loads(self.rfile.read(length))
            if "error" in row:
                failure = row
            elif row.get("done") and not pending:
                (out / f"session-{time.time_ns()}.json").write_text(json.dumps(row))
                done = True
            elif row.get("id") in pending:
                ident = row["id"]
                n = pending[ident]["plies"]
                if (
                    len(row["rows"]) != n
                    or len(row["timing"]) != n + 1
                    or not row["engine"].startswith(
                        "sf16-" + ("classical" if mode == "classical" else "nnue")
                    )
                ):
                    self.send_error(400)
                    return
                tmp = out / (ident + ".partial")
                tmp.write_text(json.dumps(row, separators=(",", ":"), allow_nan=False))
                tmp.replace(out / (ident + ".json"))
                del pending[ident]
                print(
                    len(games) - len(pending),
                    ident,
                    n,
                    round(row["elapsed"] / 1000, 2),
                    round(time.monotonic() - started, 2),
                    flush=True,
                )
            else:
                self.send_error(400)
                return
            self.send_response(204)
            self.end_headers()

    with HTTPServer(("127.0.0.1", 0), Handler) as server:
        server.timeout = 2
        print(server.server_port, flush=True)
        while time.monotonic() - started < timeout and not done and failure is None:
            server.handle_request()
    if not done:
        raise RuntimeError(failure or "Incomplete review")


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--mode", choices=["classical", "nnue"], default="classical")
    p.add_argument("--policy", choices=["human", "maia"])
    p.add_argument("--count", type=int, default=16)
    p.add_argument("--offset", type=int, default=0)
    p.add_argument("--size", type=int, default=8)
    p.add_argument("--lanes", type=int, default=4)
    p.add_argument("--run", default="classical")
    p.add_argument("--timeout", type=int, default=7200)
    serve(**vars(p.parse_args()))
