"""Choose lines by frequency, then search each distinct board from both review sides."""

import json
from concurrent.futures import ThreadPoolExecutor
from itertools import islice

import chess
import polars as pl
from opening_sample import ROOT, SAMPLES, paths, validate
from rows_v6 import ENGINE, Search
from sample_v6 import key
from score_replay_v62 import digest
from search_depth11 import convert, search, sha

REFERENCE = 16
BOUNDARY = 2
# Only the first two samples reserve windows for choosing lines.
START = dict.fromkeys(SAMPLES, 0)
START.update(october=REFERENCE, november=BOUNDARY)
BOOK = ROOT / "book.json"
C = pl.col


def standard():
    return (C("base") == 180) & (C("inc") == 0) & (C("c1") == 180) & (C("c2") == 180)


def frequencies(files, depth):
    lines = pl.scan_parquet(files).filter(standard()).select(C("line").str.split(" ")).collect()
    counts = {}
    for n in range(1, depth + 1):
        group = (
            lines.filter(C("line").list.len() >= n)
            .select(C("line").list.head(n).list.join(" "))
            .group_by("line")
            .len()
            .sort(["len", "line"], descending=[True, False])
        )
        counts[n] = dict(group.iter_rows())
    return counts


def choose(counts, exits):
    selected = {}
    for n in range(3, 7):
        ordered = list(counts[n])
        rare = [line for line in ordered[160:] if counts[n][line] >= 12]
        selected.update({line: "common" for line in ordered[:160]})
        selected.update({line: "tail" for line in sorted(rare, key=key)[:32]})
    # Exit positions have a scored parent. They never add a training line.
    eligible = (line for line in exits if line.rsplit(" ", 1)[0] in selected)
    selected.update(dict.fromkeys(islice(eligible, 80), "exit"))
    for line in list(selected):
        moves = line.split()
        for n in range(1, len(moves)):
            selected.setdefault(" ".join(moves[:n]), "prefix")
    return selected


def opening_book():
    prior = paths("october")[:REFERENCE]
    edge = paths("november")[:BOUNDARY]
    for name, files in [("october", prior), ("november", edge)]:
        for i, path in enumerate(files):
            validate(name, i, path)
    counts = frequencies(prior, 6)
    exits = frequencies(edge, 7)[7]
    counts[0] = {"": sum(counts[1].values())}
    lines = {}
    for line, group in choose(counts, exits).items():
        moves = line.split()
        n = len(moves)
        board = chess.Board()
        for san in moves:
            board.push_san(san)
        lines[line] = dict(
            group=group,
            fen=board.fen(),
            count=counts.get(n, {}).get(line, 0),
            parent=counts[n - 1][" ".join(moves[:-1])],
        )
    return lines


def evaluate(boards, workers=3, *, widths=None):
    cache = ROOT / "boards" / digest(ENGINE)
    cache.mkdir(parents=True, exist_ok=True)

    def lane(fens):
        with Search(16) as engine:
            engine.send("setoption name Use NNUE value false")
            for fen in fens:
                path = cache / (sha(fen) + ".json")
                lines = json.loads(path.read_text()) if path.exists() else [None, None]
                required = (1, 20) if widths is None else widths[fen]
                missing = [w for w in (1, 20) if w in required and lines[w == 20] is None]
                if not missing:
                    continue
                legal = {m.uci() for m in chess.Board(fen).legal_moves}
                if not legal:
                    raise ValueError("Terminal position in opening sample")
                for width in missing:
                    result, _ = search(engine, fen, width, "classical", legal, depth=12)
                    lines[width == 20] = convert(result)
                tmp = path.with_suffix(".partial")
                tmp.write_text(json.dumps(lines))
                tmp.replace(path)

    with ThreadPoolExecutor(max_workers=workers) as pool:
        list(pool.map(lane, [boards[i::workers] for i in range(workers)]))
    return {fen: json.loads((cache / (sha(fen) + ".json")).read_text()) for fen in boards}


if __name__ == "__main__":
    lines = opening_book()
    boards = sorted({chess.STARTING_FEN, *(v["fen"] for v in lines.values())})
    print(len(lines), "lines", len(boards), "positions", flush=True)
    scores = evaluate(boards)
    BOOK.write_text(json.dumps(dict(engine=digest(ENGINE), lines=lines, scores=scores)))
    print(BOOK, flush=True)
