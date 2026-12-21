"""Replay rated openings without sending outcomes or player identities to Node."""

import argparse
import json
import subprocess
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import chess
import polars as pl
from opening_sample import ROOT, paths, validate
from opening_search import BOOK, START, evaluate, standard
from rows_v6 import ENGINE
from score_replay_v62 import digest

C = pl.col
GAME = ["id", "white", "black"]
WINDOW_STRIDE = 1_000_000
TRAJECTORIES = ROOT / "trajectories"


def check_games(through):
    roster = []
    for sample in START:
        files = paths(sample)
        for i, path in enumerate(files):
            validate(sample, i, path)
        roster.extend(files)
        if sample == through:
            break
    old = sorted(Path("data/opening-clock/windows").glob("2026-11-*.parquet"))
    games = pl.scan_parquet([*roster, *old], extra_columns="ignore").select(GAME)
    duplicates = games.group_by(GAME).len().filter(C("len") > 1).collect()
    if len(duplicates):
        raise ValueError("Duplicate or overlapping games")
    return len(old)


def games(path, test):
    f = pl.read_parquet(path).filter((C("base") == C("c1")) & (C("base") == C("c2")))
    transfer = C("id").str.starts_with("0") if test else pl.lit(False)
    return f.filter(standard() | transfer).with_columns(
        reviewed_white=C("id").str.slice(1, 1).str.contains("[0-7]"),
        sweep=C("id").str.slice(2, 1) == "0",
    )


def replay(node, f, window, confirm, *, trajectory=False):
    clock_columns = [k for k in f.columns if k.startswith("c") and k[1:].isdigit()]
    inputs = f.select("line", "wr", "br", "base", "inc", "reviewed_white", "sweep", *clock_columns)
    rows = []
    for start in range(0, len(inputs), 1600):
        data = [list(r[: 7 + len(r[0].split())]) for r in inputs.slice(start, 1600).iter_rows()]
        print(json.dumps(data, separators=(",", ":")), file=node.stdin, flush=True)
        output = node.stdout.readline()
        if not output:
            raise RuntimeError("Opening forecast process stopped")
        for j, (game, values) in enumerate(zip(data, json.loads(output), strict=True), start):
            moves = game[0].split()
            for n, (p, avg, smooth, sweep, cost, *extra) in enumerate(
                values, 0 if trajectory else 2
            ):
                clocks = game[7:]
                spent = clocks[n - 3] + game[4] - clocks[n - 1] if n > 2 else 0
                if spent < 0 or not all(0 < q < 1 for q in (p, avg, smooth, *extra)):
                    raise ValueError("Invalid clock or forecast")
                rows.append((j, n, " ".join(moves[:n]), spent, p, avg, smooth, sweep, cost, *extra))
    schema = dict(
        idx=pl.UInt32,
        n=pl.Int32,
        opening=pl.String,
        spent=pl.Int32,
        p=pl.Float64,
        average=pl.Float64,
        smooth=pl.Float64,
        curve=pl.List(pl.List(pl.Float64)),
        cost=pl.Float64,
    )
    if confirm:
        schema["isotonic"] = pl.Float64
    scores = pl.DataFrame(rows, schema=schema, orient="row")
    source = f.select(*GAME, "wr", "br", "base", "inc", "result", "reviewed_white").with_row_index(
        "idx"
    )
    return (
        scores.join(source, on="idx", how="left", maintain_order="left")
        .with_columns(window=pl.lit(window), game=C("idx") + window * WINDOW_STRIDE)
        .drop("idx")
    )


def run(sample, workers=3, *, trajectory=False):
    test = sample != "october" and not trajectory
    folder = (TRAJECTORIES if trajectory else ROOT) / sample
    folder.mkdir(exist_ok=True, parents=True)
    jobs = list(enumerate(paths(sample)))[START[sample] :]

    def lane(batch):
        cmd = ["node", "bench/openings.mjs"] + (["--test"] if test else [])
        if trajectory:
            cmd.append("--trajectory")
        elif sample == "confirm":
            cmd.append("--confirm")
        with subprocess.Popen(
            cmd, cwd="app", text=True, stdin=subprocess.PIPE, stdout=subprocess.PIPE
        ) as proc:
            try:
                for i, path in batch:
                    f = games(path, test)
                    if len(f) >= WINDOW_STRIDE:
                        raise ValueError("Game index overflow")
                    result = replay(proc, f, i, test and sample == "confirm", trajectory=trajectory)
                    result.write_parquet(folder / path.name)
                    print(sample, i, len(f), len(result), flush=True)
            finally:
                proc.stdin.close()
            if proc.wait():
                raise RuntimeError("Replay failed")

    with ThreadPoolExecutor(max_workers=workers) as pool:
        list(pool.map(lane, [jobs[i::workers] for i in range(workers)]))


def first_exit(line, book, start=3):
    """Return the first unadjusted continuation of a scored opening, if observed."""
    moves = line.split()
    for n in range(start, len(moves) + 1):
        prefix = " ".join(moves[:n])
        if n == 7 or prefix not in book:
            return prefix if n > start else None
    return None


def valid_through(n):
    if n <= 2:
        return C(f"c{n}").is_not_null()
    return pl.all_horizontal(
        C(f"c{i}").is_between(0, C(f"c{i - 2}") + C("inc")).fill_null(False)
        for i in range(3, n + 1)
    )


def continuations(book, sample, *, workers=3):
    """Search one continuation per game. All parent boards must already be known."""
    extra = {}
    for line in sample["line"].unique():
        parent, move = line.rsplit(" ", 1)
        board = chess.Board(book["lines"][parent]["fen"])
        board.push_san(move)
        extra[line] = {"fen": board.fen()}
    widths = {}
    for line, white in sample.select("line", "reviewed_white").iter_rows():
        reviewed_to_move = (len(line.split()) % 2 == 0) == white
        widths.setdefault(extra[line]["fen"], set()).add(20 if reviewed_to_move else 1)
    book["scores"].update(evaluate(sorted(widths), workers=workers, widths=widths))
    book["lines"].update(extra)
    (ROOT / "exits.json").write_text(json.dumps(book))
    with subprocess.Popen(
        ["node", "bench/openings.mjs", "--exits"],
        cwd="app",
        text=True,
        stdin=subprocess.PIPE,
        stdout=subprocess.PIPE,
    ) as proc:
        rows = replay(proc, sample, 0, False)
        proc.stdin.close()
        if proc.wait():
            raise RuntimeError("Exit replay failed")
    last = rows.filter(C("n") == C("n").max().over("game"))
    if last["opening"].to_list() != sample["line"].to_list():
        raise ValueError("Incomplete exit replay")
    return last.select(*GAME, "n", "p")


def replay_exits(sample_name="confirm"):
    # Extend a separate copy of the search results without changing any fitted lines.
    book = json.loads(BOOK.read_text())
    start = 1 if sample_name == "holdout" else 3
    sample = (
        pl.concat(
            [
                games(path, True).filter(
                    standard() & C("id").str.slice(3, 2).str.contains("^0[0-3]$")
                )
                for path in paths(sample_name)
            ]
        )
        .with_columns(
            line=C("line").map_elements(
                lambda line: first_exit(line, book["lines"], start), return_dtype=pl.String
            )
        )
        .filter(
            pl.any_horizontal(
                (C("line").str.split(" ").list.len() == n) & valid_through(n)
                for n in range(start + 1, 8)
            )
        )
    )
    last = continuations(book, sample)
    folder = TRAJECTORIES if sample_name == "holdout" else ROOT
    last.write_parquet(folder / "exits.parquet")
    print("Replayed", len(last), "exits", flush=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("sample", choices=["october", "november", "confirm"])
    selected = parser.parse_args().sample
    if json.loads(BOOK.read_text())["engine"] != digest(ENGINE):
        raise ValueError("Stockfish has changed")
    print(
        "Checked game IDs including", check_games(selected), "earlier November windows", flush=True
    )
    subprocess.run(["node", "bench/openings.mjs", "--build"], cwd="app", check=True)
    run(selected)
    if selected == "confirm":
        replay_exits()
