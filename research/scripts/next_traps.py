"""Measure attractive mistakes and actual refutations in the complete grading panel."""

import chess
import numpy as np
from browser_nnue_v61 import DIGEST, NET
from failure_v61 import estimate
from grading_replay import records, sources, validate
from grading_search import PLAN, ROOT, november
from label_replay_v62 import checked, read
from mistake_rows import scalar
from next_score import save
from rows_v6 import ENGINE, Search, parse
from score_replay_v62 import digest

from swindlefish.winprob.mistake import value


def select(lines, top):
    # Compare moves on the same board at roughly equal engine cost.
    costs = {m: value(lines[0][1]) - value(cp) for m, cp, _ in lines}
    if len(top) != min(3, len(lines)) or len(set(top)) != len(top) or not set(top) <= set(costs):
        raise ValueError("Invalid human ranking")
    lure = next((m for m in top if costs[m] >= 0.15), None)
    if lure is None:
        return None
    controls = [
        m
        for m, cost in costs.items()
        if m not in top and cost >= 0.15 and abs(cost - costs[lure]) <= 0.05
    ]
    control = min(controls, key=lambda m: abs(costs[m] - costs[lure]), default=None)
    return lure, control, top.index(lure) + 1, costs[lure]


def points(b, sf):
    if b.is_checkmate():
        return 0.0
    if b.is_game_over():
        return 0.5
    return value(scalar(*sf.evaluate(b.fen(), 10)))


def verify_line(sf, fen, move, reply):
    b = chess.Board(fen)
    before = points(b, sf)
    b.push_uci(move)
    after = points(b, sf)
    if reply is None:
        return before + after - 1, None
    b.push_uci(reply)
    return before + after - 1, after + points(b, sf) - 1


def opportunities(game, review, lines, sf):
    san = parse(game["pgn"])["moves"]
    for r in checked(game, review | {"candidates": lines}):
        i = r["ply"]
        found = select(lines[i], review["rows"][i]["top"])
        if not found:
            yield None
            continue
        lure, control, rank, loss = found
        took = r["played"] == lure
        reply = confirmed = refuted = independent = None
        if took:
            if i + 1 < len(san):
                reply = san[i + 1]
                board = chess.Board(r["fen"])
                board.push_uci(lure)
                reply = board.push_san(reply).uci()
                end = (
                    0.0
                    if board.is_checkmate()
                    else 0.5
                    if board.is_game_over()
                    else value(lines[i + 2][0][1])
                )
                refuted = value(lines[i + 1][0][1]) + end - 1 <= 0.05
            drop, cost = verify_line(sf, r["fen"], lure, reply)
            confirmed = drop >= 0.15
            if confirmed and cost is not None:
                independent = cost <= 0.05
        yield dict(
            site=game["id"],
            rank=rank,
            loss=loss,
            took=took,
            paired=control is not None,
            alternative=r["played"] == control,
            low=r["stm_clock"] < 10,
            confirmed=confirmed,
            refuted=refuted,
            independent=independent,
        )


def rate(rows, key):
    selected = [r for r in rows if r[key] is not None]
    if not selected:
        return dict(n=0)
    sites, group = np.unique([r["site"] for r in selected], return_inverse=True)
    outcomes = np.array([r[key] for r in selected], dtype=float)
    return dict(
        n=len(selected), games=len(sites), sum=int(outcomes.sum()), **estimate(group, outcomes)
    )


def summarize(rows):
    paired = [r | dict(lift=int(r["took"]) - int(r["alternative"])) for r in rows if r["paired"]]
    return dict(
        uptake=rate(rows, "took"),
        control=rate(paired, "alternative"),
        matched=rate(paired, "took"),
        difference=rate(paired, "lift"),
        confirmed=rate(rows, "confirmed"),
        preserved=rate(rows, "refuted"),
        confirmed_preserved=rate(rows, "independent"),
        by_rank=[rate([r for r in rows if r["rank"] == k], "took") for k in (1, 2, 3)],
        under10=rate([r for r in rows if r["low"]], "took"),
        at_least10=rate([r for r in rows if not r["low"]], "took"),
    )


def run():
    games = november()
    folder = ROOT / "november"
    validate(games, folder, PLAN)
    reviews = folder / "reviews"
    if read(reviews / "manifest.json") != dict(
        files=sources(), search=digest(folder / "manifest.json")
    ):
        raise ValueError("Rebuild app forecasts")
    network = ENGINE.parent / NET
    if digest(network) != DIGEST:
        raise ValueError("Unexpected NNUE")
    rows = []
    total = 0
    with Search(16) as sf:
        sf.send(
            f"setoption name Use NNUE value true\nsetoption name EvalFile value {network.resolve()}"
        )
        sf.ready()
        for idx, game in enumerate(games, 1):
            lines, source = records(game, folder)
            review = read(reviews / (game["id"] + ".json"))
            if review["source"] != source:
                raise ValueError("Stale review")
            for r in opportunities(game, review, lines, sf):
                total += 1
                if r is not None:
                    rows.append(r)
            if idx % 200 == 0:
                print(idx, total, len(rows), flush=True)
    if total != 64987:
        raise ValueError("Different grading panel")
    save("traps", dict(decisions=total, games=len(games), judge=DIGEST, **summarize(rows)))


if __name__ == "__main__":
    run()
