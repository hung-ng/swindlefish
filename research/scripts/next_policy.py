"""Score legal moves and cached Stockfish candidate lists on paired games."""

import json
from pathlib import Path

import numpy as np
from next_policy_clock import CONTEXT, matrix
from next_policy_data import OUT, digest, identity
from next_policy_models import CHECKSUM, USE, read_rows
from next_policy_verify import REPORT, verify_inputs, verify_report
from sample_v6 import WINDOWS, key, read

from swindlefish.data.extract import parse_headers

PAIRS = [
    ("maia3", "maia"),
    ("maia3", "board"),
    ("maia3", "blitz"),
    ("maia3", "rapid"),
    ("maia3", "stockfish"),
    ("board", "maia"),
    ("blind", "maia3"),
    ("control", "blind"),
    ("own", "control"),
    ("both", "own"),
    ("both", "control"),
    ("both", "blind"),
    ("both", "maia3"),
]
FLOOR = 1e-8


def interval(values):
    """Input is one paired mean difference per game."""
    delta = np.mean(values)
    margin = 1.96 * np.std(values, ddof=1) / np.sqrt(len(values))
    return [round(float(v), 7) for v in (delta, delta - margin, delta + margin)]


def by_game(group, values):
    return np.bincount(group, weights=values) / np.bincount(group)


def candidate_arrays(rows):
    width = max(len(r["x"]["moves"]) for r in rows)
    y = np.zeros(len(rows), dtype=int)
    ranks = np.zeros((len(rows), width), dtype=int)
    legal = np.zeros_like(ranks, dtype=bool)
    for i, row in enumerate(rows):
        moves = row["x"]["moves"]
        y[i] = moves.index(row["played"])
        legal[i, : len(moves)] = True
        if len(row["sf"]) != min(20, len(moves)):
            raise ValueError("Missing candidates")
        for rank, move in enumerate(row["sf"], start=1):
            ranks[i, moves.index(move)] = rank
    return y, legal, ranks


def hits(scores, y, mask):
    # Stable sorting breaks ties in UCI order. Never credit a masked or padded move.
    order = np.argsort(-np.where(mask, scores, -np.inf), axis=1, kind="stable")[:, :3]
    result = (order == y[:, None]) & mask[np.arange(len(y)), y, None]
    return result[:, 0], result.any(1)


def scores(p, y, legal, candidates):
    if (
        not np.isfinite(p).all()
        or (p < 0).any()
        or p[~legal].any()
        or not np.allclose(p.sum(1), 1, rtol=1e-6)
    ):
        raise ValueError("Invalid legal distribution")
    p = p.astype(float)
    actual = p[np.arange(len(y)), y]
    first, three = hits(p, y, legal)
    restricted_first, restricted_three = hits(p, y, candidates)
    return dict(
        first=first,
        top3=three,
        nll=-np.log(np.maximum(actual, FLOOR)),
        brier=np.square(p).sum(1) - 2 * actual + 1,
        confidence=p.max(1),
        restricted_first=restricted_first,
        restricted_top3=restricted_three,
    )


def summarize(games, metrics, covered, *, detail=True):
    _, group = np.unique(games, return_inverse=True)
    means = {
        name: {k: by_game(group, v) for k, v in values.items()} for name, values in metrics.items()
    }
    result = dict(
        games=len(np.unique(games)),
        decisions=len(games),
        covered=int(covered.sum()),
        coverage=round(float(by_game(group, covered).mean()), 7),
    )
    fields = ("first", "top3", "nll")
    result["game"] = {
        name: {k: round(float(np.mean(v)), 7) for k, v in values.items() if detail or k in fields}
        for name, values in means.items()
    }
    if detail:
        result["turn"] = {
            name: {k: round(float(np.mean(v)), 7) for k, v in values.items()}
            for name, values in metrics.items()
        }
    pairs = PAIRS if detail else [("maia3", "maia"), ("both", "blind")]
    result["paired"] = {
        f"{a}-{b}": {k: interval(means[a][k] - means[b][k]) for k in fields if k in means[b]}
        for a, b in pairs
    }
    return result


def board_key(row):
    return " ".join(row["x"]["history"][-1].split()[:4])


def slices(rows, seen):
    rating = np.array([r["x"]["stm"] for r in rows])
    ply = np.array([r["x"]["ply"] for r in rows])
    clock = np.array([r["x"]["clock"] for r in rows])
    pace = np.array([r["x"]["base"] + 40 * r["x"]["inc"] for r in rows])
    return {
        "under_3": clock < 3,
        "under_10": clock < 10,
        "at_least_10": clock >= 10,
        "below_1100": rating < 1100,
        "1100_1900": (rating >= 1100) & (rating <= 1900),
        "above_1900": rating > 1900,
        "first_10": ply < 10,
        "after_10": ply >= 10,
        "pace_below_180": pace < 180,
        "pace_180_to_479": (pace >= 180) & (pace < 480),
        "pace_480_up": pace >= 480,
        "new_board": np.array([board_key(row) not in seen for row in rows]),
    }


def accounts(split, wanted):
    """Read names only from the sampled games. Keep hashed identities in memory."""
    folder, month = {
        "september": ("v6", "09"),
        "october": ("v6", "10"),
        "november": ("v61", "11"),
    }[split]
    participants = {}
    for window in range(WINDOWS):
        path = Path(f"data/{folder}/windows/2026-{month}-{window}.zst")
        for raw in read(path):
            h = parse_headers(raw.partition("\n\n")[0])
            game = identity(h["Site"])
            if game in wanted:
                participants[game] = {key(h[color].casefold()) for color in ("White", "Black")}
    if participants.keys() != wanted:
        raise ValueError("Incomplete account roster")
    return participants


def independent_games(earlier, participants):
    """Post-hoc sensitivity. Keep a game only when neither player has appeared."""
    present = set().union(*participants.values())
    selected, used = set(), set(earlier)
    for game in sorted(participants):
        pair = participants[game]
        if used.isdisjoint(pair):
            selected.add(game)
            used.update(pair)
    return selected, dict(
        players=len(present),
        seen_earlier=len(earlier & present),
        games_with_previous_player=sum(not earlier.isdisjoint(p) for p in participants.values()),
        independent_games=len(selected),
    )


def evaluate(split, seen, used, earlier):
    rows, source = read_rows(split)
    games = np.array([r["game"] for r in rows])
    if not used.isdisjoint(games):
        raise ValueError("Game overlap")
    used.update(games)
    y, legal, ranks = candidate_arrays(rows)
    in_set = ranks > 0
    played_rank = ranks[np.arange(len(rows)), y]
    covered = played_rank > 0
    metrics = {"stockfish": dict(first=played_rank == 1, top3=covered & (played_rank <= 3))}
    clipped = {}
    for name in (*USE, *CONTEXT):
        p = matrix(name, rows, split, source)
        metrics[name] = scores(p, y, legal, in_set)
        clipped[name] = int((p[np.arange(len(y)), y] < FLOOR).sum())
    report = summarize(games, metrics, covered)
    report["floored"] = clipped
    players = accounts(split, set(games))
    if split == "november":
        independent, report["players"] = independent_games(earlier, players)
        groups = slices(rows, seen)
        groups["independent_players"] = np.isin(games, list(independent))
        report["slices"] = {
            key: summarize(
                games[mask],
                {m: {k: v[mask] for k, v in d.items()} for m, d in metrics.items()},
                covered[mask],
                detail=False,
            )
            for key, mask in groups.items()
        }
    else:
        earlier.update(*players.values())
    return report


def main():
    from importlib.metadata import version

    expected = verify_inputs()
    rows, _ = read_rows("september")
    seen = {board_key(row) for row in rows}
    used = {row["game"] for row in rows}
    if len(used) != len(rows):
        raise ValueError("Repeated training game")
    earlier = set().union(*accounts("september", used).values())
    report = dict(
        inputs=json.loads((OUT / "inputs.json").read_text()),
        protocol=digest(Path("docs/next-policy-protocol.md")),
        weights=CHECKSUM,
        checks=json.loads((OUT / "checks.json").read_text()),
        torch=version("torch"),
        numpy=np.__version__,
    )
    for split in ("october", "november"):
        report[split] = evaluate(split, seen, used, earlier)
        print(split, report[split]["game"], flush=True)
    content = (json.dumps(report, indent=2, allow_nan=False) + "\n").encode()
    verify_report(expected, content)
    REPORT.write_bytes(content)


if __name__ == "__main__":
    main()
