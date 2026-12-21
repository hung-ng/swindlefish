"""Prepare full Maia references and run a local browser parity check."""

from __future__ import annotations

import argparse
import hashlib
import json
import subprocess
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import chess

from swindlefish.engines.maia import MAIA_RATINGS, MaiaEngine, nearest_maia_rating

ROOT = Path("data/v62/maia")
ORT = ROOT / "node_modules/onnxruntime-web/dist"
RUNTIME = ["ort.wasm.min.mjs", "ort-wasm-simd-threaded.mjs", "ort-wasm-simd-threaded.wasm"]
SPECIAL = [
    chess.STARTING_FEN,
    "r3k2r/8/8/8/8/8/8/R3K2R w KQkq - 19 30",
    "r3k2r/8/8/8/8/8/8/R3K2R b KQkq - 19 30",
    "7k/8/8/2Pp4/8/8/8/7K w - d6 0 22",
    "7k/8/8/8/2pP4/8/8/7K b - d3 0 22",
    "1r1r2k1/2P5/8/8/8/8/8/6K1 w - - 0 31",
    "6k1/8/8/8/8/8/2p5/1R1R2K1 b - - 0 31",
    "k7/8/1K6/8/8/8/8/7R b - - 0 1",
]


def sha(file):
    return hashlib.sha256(file.read_bytes()).hexdigest()


def positions():
    sites = set()
    for i in range(8):
        source = Path(f"data/v6/mistakes/test-2026-10-{i}.jsonl")
        with source.open() as f:
            for line in f:
                row = json.loads(line)
                if row["site"] in sites:
                    raise ValueError("Repeated game")
                sites.add(row["site"])
                yield row["fen"], row["stm_rating"], row["played"]
    if len(sites) != 3200:
        raise ValueError("Expected the complete October sample")
    for fen in SPECIAL:
        yield fen, 1500, None


def models():
    ROOT.mkdir(exist_ok=True, parents=True)
    hashes = {}
    for band in MAIA_RATINGS:
        weights = Path(f"engines/weights/maia-{band}.pb.gz")
        model = ROOT / f"maia-{band}.onnx"
        temp = model.with_suffix(".partial")
        subprocess.run(["lc0", "leela2onnx", f"--input={weights}", f"--output={temp}"], check=True)
        temp.replace(model)
        hashes[weights.name] = sha(weights)
        hashes[model.name] = sha(model)
    return hashes


def prepare():
    cases = list(positions())
    hashes = models()
    rows = []
    for band in MAIA_RATINGS:
        weights = Path(f"engines/weights/maia-{band}.pb.gz")
        with MaiaEngine(weights) as engine:
            engine.set_option("Threads", "1")
            for fen, elo, played in cases:
                if nearest_maia_rating(elo) != band:
                    continue
                board = chess.Board(fen)
                policy = {m.uci(): p for m, p in engine.policy(board).items()}
                if not board.is_valid() or set(policy) != {m.uci() for m in board.legal_moves}:
                    raise ValueError(f"Invalid board or incomplete reference at {fen}")
                if played and played not in policy:
                    raise ValueError(f"Illegal move at {fen}")
                rows.append(dict(fen=board.fen(), elo=elo, played=played, policy=policy))
            print(band, len(rows), flush=True)
    (ROOT / "reference.json").write_text(
        json.dumps(dict(engine=engine.identity, hashes=hashes, rows=rows))
    )


def inputs(rows):
    return [dict(fen=r["fen"], elo=r["elo"]) for r in rows]


PAGE = b"""<!doctype html>
<meta charset=utf-8><title>Maia local benchmark</title>
<pre>Loading worker</pre><script>
const log = document.querySelector("pre");
const worker = new Worker("/maia_browser_v62.mjs", {type:"module"});
worker.onmessage = event => log.textContent = event.data;
worker.onerror = event => log.textContent = event.message;
</script>"""


def files(reference):
    scripts = Path(__file__).parent
    static = [
        (scripts / "maia_v62.mjs", "text/javascript"),
        (scripts / "maia_browser_v62.mjs", "text/javascript"),
        (Path("app/node_modules/chess.js/dist/esm/chess.js"), "text/javascript"),
    ]
    for name in RUNTIME:
        static.append(
            (ORT / name, "application/wasm" if name.endswith("wasm") else "text/javascript")
        )
    for band in MAIA_RATINGS:
        path = ROOT / f"maia-{band}.onnx"
        if sha(path) != reference["hashes"][path.name]:
            raise ValueError(f"Wrong model for {band}")
        static.append((path, "application/octet-stream"))
    return static


def serve(out):
    if out.exists():
        raise FileExistsError(f"Choose a new output file instead of {out}")
    source = (ROOT / "reference.json").read_bytes()
    reference = json.loads(source)
    assets = {"/" + path.name: (mime, path.read_bytes()) for path, mime in files(reference)}
    assets["/"] = ("text/html", PAGE)
    assets["/cases"] = ("application/json", json.dumps(inputs(reference["rows"])).encode())
    done = threading.Event()
    received = []

    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *_):
            pass

        def local(self):
            port = self.server.server_port
            return self.headers.get("Host") in {f"127.0.0.1:{port}", f"localhost:{port}"}

        def do_GET(self):
            if not self.local() or self.path not in assets:
                self.send_error(404)
                return
            mime, data = assets[self.path]
            self.send_response(200)
            self.send_header("Content-Type", mime)
            self.send_header("Content-Length", str(len(data)))
            self.send_header("Cache-Control", "no-store")
            self.send_header("Cross-Origin-Resource-Policy", "same-origin")
            self.end_headers()
            self.wfile.write(data)

        def do_POST(self):
            length = int(self.headers.get("Content-Length", 0))
            if (
                not self.local()
                or self.headers.get("Origin") != "http://" + self.headers["Host"]
                or self.path != "/record"
                or not 0 < length <= 16 * 1024 * 1024
                or done.is_set()
            ):
                self.send_error(400)
                return
            received.append(json.loads(self.rfile.read(length)))
            self.send_response(204)
            self.end_headers()
            done.set()

    with ThreadingHTTPServer(("127.0.0.1", 0), Handler) as server:
        print(f"Open http://127.0.0.1:{server.server_port}/ in a private tab", flush=True)
        server.timeout = 0.4
        end = time.monotonic() + 240
        while not done.is_set() and time.monotonic() < end:
            server.handle_request()
    if not received:
        raise TimeoutError("No result in four minutes")
    (result,) = received
    if "error" in result:
        raise RuntimeError(result["error"])
    result["inputs"] = {p: hashlib.sha256(data).hexdigest() for p, (_, data) in assets.items()}
    result["reference"] = hashlib.sha256(source).hexdigest()
    with out.open("x") as f:
        json.dump(result, f)
    print("Saved", out)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("step", choices=["models", "prepare", "serve"])
    parser.add_argument("--run", default="browser")
    args = parser.parse_args()
    if Path(args.run).name != args.run or args.run in ("", "reference", "package"):
        parser.error("Choose a simple run name")
    if args.step == "models":
        models()
    elif args.step == "prepare":
        prepare()
    else:
        serve(ROOT / f"{args.run}.json")


if __name__ == "__main__":
    main()
