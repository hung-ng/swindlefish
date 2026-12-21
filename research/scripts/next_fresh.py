"""Test two previously chosen clock adjustments on new November games."""

import json
from collections import Counter
from pathlib import Path

import numpy as np
import polars as pl
from clock_v62 import MODEL as SHORT
from clock_v62 import panel
from fit_v61 import played
from next_fresh_sample import COUNT, ROOT, WINDOWS, eligible, load, read
from next_score import MODEL, paired, player_interval, save, separate
from next_time import flag_matrix, flag_probabilities, groups, live, score_matrix
from sample_v6 import CAL

from swindlefish.winprob.clock_v62 import clock_risk
from swindlefish.winprob.v6 import regularized
from swindlefish.winprob.v61 import bounded, logits


def adjust(f, z, weights):
    own, other = weights[3:5]
    if not own <= 0 <= other:
        raise ValueError("Clock slopes must favor extra time for the mover")
    own_spent = np.clip(1 - f["stm_clock"].to_numpy() / 10, 0, 1)
    opp_spent = np.clip(1 - f["opp_clock"].to_numpy() / 10, 0, 1)
    return z + (f["increment"].to_numpy() == 0) * (own * own_spent + other * opp_spent)


def predictions(f, weights):
    z = logits(MODEL, f)
    return (
        bounded(f, z),
        bounded(f, adjust(f, z, weights)),
        bounded(f, score_matrix(f, z) @ weights),
    )


def check(f, weights):
    p, q, wide = predictions(f, weights)
    return dict(simple=paired(f, p, q), full=paired(f, p, wide))


def player_check(primary, weights):
    keep = set(primary["site"])
    players = {}
    for i in range(WINDOWS):
        for raw in read(ROOT / f"{i}.zst"):
            g = eligible(raw)
            if g["site"] in keep:
                players[g["site"]] = (g["white_id"], g["black_id"])
    counts = Counter(player for pair in players.values() for player in pair)
    p, q, _ = predictions(primary, weights)
    return dict(
        players=len(counts),
        repeated=sum(n > 1 for n in counts.values()),
        most_games=max(counts.values()),
        turn_ci=player_interval(primary, p, q, players, equal_games=False),
    )


def run():
    prior, f = load()
    sept, _ = panel([CAL])
    separate(f, sept)
    study = json.loads(Path("docs/next-time.json").read_text())
    score = study["score_weights"]
    short = json.loads(SHORT.read_text())
    x = flag_matrix(sept, clock_risk(MODEL, short, sept))
    n = x.shape[1] - 1
    by_turn = regularized(
        x,
        sept["flagged"].to_numpy().astype(float),
        [1] + [0] * n,
        [(1, 1)] + [(-0.6, 0.6)] * n,
        penalty=35,
    )
    low = f.filter(pl.col("stm_clock") < 3)
    primary = played(low).filter(pl.col("increment") == 0)
    original, simple, wide = predictions(low, score)
    p, q = flag_probabilities(low, short, by_turn)
    _, game = flag_probabilities(low, short, study["flag_weights"])
    base_live = live(low, original, p)
    simple_live = live(low, simple, p)
    focus = low["increment"].to_numpy() == 0
    windows = []
    for i in range(WINDOWS):
        result = check(primary.filter(pl.col("window") == i), score)["simple"]
        windows.append(
            dict(
                window=i,
                games=result["games"],
                rows=result["rows"],
                turn=result["turn"]["delta"],
                game=result["delta"],
            )
        )
    save(
        "fresh",
        dict(
            prior=prior,
            games=COUNT * WINDOWS,
            weights=score,
            flag_by_turn=by_turn,
            primary=check(primary, score),
            repeated_players=player_check(primary, score),
            windows=windows,
            general=check(f.filter(pl.col("general")), score),
            increment=check(played(low).filter(pl.col("increment") > 0), score),
            increment_after_start=check(
                played(low).filter((pl.col("increment") > 0) & (pl.col("ply_index") > 1)), score
            ),
            live_no_increment=paired(low.filter(focus), base_live[focus], simple_live[focus]),
            live_simple=paired(low, base_live, simple_live),
            live_full=paired(low, base_live, live(low, wide, p)),
            flags_game=groups(low, p, game, "flagged"),
            flags_turn=groups(low, p, q, "flagged"),
            live_flags_game=paired(low, base_live, live(low, original, game)),
            live_flags_turn=paired(low, base_live, live(low, original, q)),
        ),
    )


if __name__ == "__main__":
    run()
