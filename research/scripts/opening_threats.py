"""Explore queen mating threats on f7 and f2 beyond the supported opening list."""

import argparse
import json
import subprocess

import chess
import numpy as np
import polars as pl
from compact_reports import write_report
from opening_continuity import bounded_step, limit_updates, positions, scored
from opening_fit import offsets, taper
from opening_followup import sources
from opening_games import candidate
from opening_replay import GAME, check_games, replay
from opening_sample import REPORTS
from opening_score import groups, paired
from opening_search import BOOK, ROOT
from opening_search import evaluate as search_boards
from rows_v6 import parse
from validate_v5 import losses

C = pl.col


def queen_mate(board):
    """Can the side to move deliver mate with a queen on the opponent's f-pawn square?"""
    square = chess.F7 if board.turn else chess.F2
    for origin in board.attackers(board.turn, square) & board.pieces(chess.QUEEN, board.turn):
        move = chess.Move(origin, square)
        if board.is_legal(move):
            board.push(move)
            mate = board.is_checkmate()
            board.pop()
            if mate:
                return True
    return False


def first_threat(moves):
    """After a hypothetical pass, is there a queen mate? Check the real reply separately."""
    if not any(m.startswith("Q") for m in moves[:12]):
        return None
    board = chess.Board()
    for n, san in enumerate(moves[:12], 1):
        board.push_san(san)
        if board.is_check():
            continue
        board.push(chess.Move.null())
        threat = queen_mate(board)
        board.pop()
        if threat:
            exposed = False
            if n < len(moves):
                board.push_san(moves[n])
                exposed = queen_mate(board)
            return n, exposed
    return None


def attacks(sample, lines):
    source = sources(sample)
    rows = []
    field = "line" if sample == "return" else "pgn"
    for site, white, black, window, wr, br, text in source.select(
        *GAME, "window", "wr", "br", field
    ).iter_rows():
        moves = text.split()[:13] if field == "line" else parse(text)["moves"][:-1][:13]
        event = first_threat(moves)
        if event is None:
            continue
        n, exposed = event
        defender = br if n % 2 else wr
        supported = " ".join(moves[:n]) in lines
        rows.append((site, white, black, window, defender, n, supported, exposed))
    cols = [*GAME, "window", "defender", "n", "supported", "exposed"]
    return pl.DataFrame(rows, schema=cols, orient="row").with_row_index("game")


def predictions(train, test):
    pooled = train["exposed"].mean()
    band = C("defender")
    levels = {
        "below_1400": band < 1400,
        "middle": band.is_between(1400, 1799),
        "high": band >= 1800,
    }
    rates = {}
    for key, mask in levels.items():
        y = train.filter(mask)["exposed"]
        rates[key] = (y.sum() + 40 * pooled) / (len(y) + 40)
    predicted = np.select(
        [test.select(mask).to_series().to_numpy() for mask in levels.values()], list(rates.values())
    )
    return pooled, predicted, levels


def evaluate(train, test):
    pooled, predicted, levels = predictions(train, test)
    result = dict(training=len(train), games=len(test), misses=test["exposed"].sum(), pooled=pooled)
    masks = dict(
        all=pl.lit(True),
        outside=~C("supported"),
        inside=C("supported"),
        f7=C("n") % 2 == 1,
        f2=C("n") % 2 == 0,
        **levels,
    )
    for key, mask in masks.items():
        f = test.with_columns(predicted=pl.Series(predicted)).filter(mask)
        y = f["exposed"].to_numpy().astype(float)
        delta = losses(y, f["predicted"].to_numpy()) - losses(y, np.full(len(y), pooled))
        result[key] = dict(
            games=len(y),
            misses=int(y.sum()),
            expected=f["predicted"].mean(),
            rated_vs_pooled=paired(delta, groups(f)),
        )
    return result


def boards(test, book):
    """Extend the board cache through the threat, never through the actual reply."""
    source = sources("tactics").join(test.select(*GAME, "n"), on=GAME, validate="1:1")
    rows = []
    widths = {}
    for row in source.iter_rows(named=True):
        game = parse(row["pgn"])
        n = row["n"]
        board = chess.Board()
        prefix = []
        for move in game["moves"][:n]:
            board.push_san(move)
            prefix.append(move)
            line = " ".join(prefix)
            fen = board.fen()
            book["lines"].setdefault(line, {"fen": fen})
            if fen not in book["scores"]:
                width = 20 if board.turn == row["reviewed_white"] else 1
                widths.setdefault(fen, set()).add(width)
        clocks = {f"c{i + 1}": int(t) for i, t in enumerate(game["clock"][:n])}
        rows.append(
            {
                **{
                    k: row[k]
                    for k in [*GAME, "wr", "br", "base", "inc", "reviewed_white", "sweep", "result"]
                },
                "line": " ".join(prefix),
                **clocks,
            }
        )
    return pl.DataFrame(rows, infer_schema_length=None), widths


def replay_threats(test, book, workers):
    inputs, widths = boards(test, book)
    print(len(test), "threats,", len(widths), "extra boards", flush=True)
    book["scores"].update(search_boards(sorted(widths), workers, widths=widths))
    (ROOT / "exits.json").write_text(json.dumps(book))
    with subprocess.Popen(
        ["node", "bench/openings.mjs", "--exits", "--trajectory"],
        cwd="app",
        text=True,
        stdin=subprocess.PIPE,
        stdout=subprocess.PIPE,
    ) as proc:
        try:
            f = replay(proc, inputs, 0, False, trajectory=True)
        finally:
            proc.stdin.close()
        if proc.wait():
            raise RuntimeError("Threat replay failed")
    return f.sort("game", "n").with_columns(
        cell=pl.concat_str("n", C("reviewed_white") != (C("n") % 2 == 1), separator="/")
    )


def forecasts(raw, test, lines, model):
    n = raw["n"].to_numpy()
    p = raw["p"].to_numpy()
    active = raw["opening"].is_in(lines).to_numpy()
    target = taper(p, offsets(raw, model, "shared"), np.maximum(3, n))
    old = limit_updates(p, np.where(active, target, p), n, 1, 12)
    final = raw.with_columns(
        old=pl.Series(old), previous=C("p").shift(1), adjusted=pl.Series(old).shift(1)
    ).filter(C("n") == C("n").max().over("game"))
    f = test.join(
        final.select(*GAME, "n", "p", "old", "previous", "adjusted", "result"),
        on=[*GAME, "n"],
        validate="1:1",
    )
    if len(f) != len(test):
        raise ValueError("Missing positions in threat replay")
    return f.with_columns(
        actual=(1 + C("result") * pl.when(C("n") % 2 == 1).then(1).otherwise(-1)) / 2
    )


def check_overlap(f, choice):
    """Two replays reach the same threat independently inside the opening list."""
    key = [*GAME, "n"]
    name = choice["name"]
    prior = scored(positions("tactics"), choice["model"], [name])
    shared = f.join(prior.select(*key, "p", name), on=key, validate="1:1")
    if len(shared) != f["supported"].sum() or not shared["supported"].all():
        raise ValueError("Threat coverage differs from the opening replay")
    for a, b in [("p", "p_right"), ("old", name)]:
        if not np.allclose(shared[a], shared[b], atol=1e-12, rtol=0):
            raise ValueError("Threat scores differ from the opening replay")
    return len(shared)


def bonuses(f, pooled):
    p, old, risk, previous, adjusted = [
        f[k].to_numpy() for k in ("p", "old", "predicted", "previous", "adjusted")
    ]
    options = {}
    for key, amount in [("bonus", risk), ("centered", risk - pooled)]:
        target = np.clip(old + amount * (1 - old), p - 0.02, p + 0.02)
        options[key] = pl.Series(bounded_step(previous, p, adjusted, target))
    return f.with_columns(**options)


def effects(f):
    y = f["actual"].to_numpy()
    old = f["old"].to_numpy()
    ref = losses(y, old)
    cluster = groups(f)
    result = dict(
        actual=float(y.mean()), prior=float(old.mean()), residual=paired(y - old, cluster)
    )
    for k in ("bonus", "centered"):
        delta = losses(y, f[k].to_numpy()) - ref
        result[k] = dict(
            score=f[k].mean(),
            changed=(abs(f[k] - f["old"]) > 1e-12).sum(),
            change=paired(delta, cluster),
        )
    return result


def run(workers):
    check_games("tactics")
    choice = candidate()
    book = json.loads(BOOK.read_text())
    lines = [k for k in book["lines"] if len(k.split()) <= 6]
    train = attacks("return", lines)
    test = attacks("tactics", lines)
    result = evaluate(train, test)
    pooled, risk, levels = predictions(train, test)
    raw = replay_threats(test, book, workers)
    rated = test.with_columns(predicted=pl.Series(risk))
    f = bonuses(forecasts(raw, rated, lines, choice["model"]), pooled)
    result["verified"] = check_overlap(f, choice)
    masks = dict(all=pl.lit(True), outside=~C("supported"), inside=C("supported"), **levels)
    result["outcomes"] = {k: effects(f.filter(v)) for k, v in masks.items()}
    write_report(REPORTS / "opening-threats.json", result)
    print(result["outcomes"]["all"])


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--workers", type=int, default=6, choices=range(1, 11))
    run(parser.parse_args().workers)
