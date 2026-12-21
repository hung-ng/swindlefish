"""Construct pregame profiles from earlier Chess.com games of the same time class."""

import json
from bisect import bisect_left
from collections import defaultdict
from datetime import UTC, datetime
from pathlib import Path

import chess
import numpy as np
from collect_chesscom import _fit_player
from next_chesscom_search import SOURCE, digest, names, raw_games, roster
from rows_v6 import parse
from score_chesscom import normalise_pgn

from swindlefish.data.extract import ineligible_reason, parse_headers
from swindlefish.data.games import parse_time_control

CACHE = Path("data/next/profiles.json")
RATING = ["experience", "trend", "volatility"]
STYLE = ["observed", "pace", "pressure", "flags", "captures", "checks", "dropped_lead", "comeback"]


def targets(games):
    by_link = {g["site"]: g for g in games}
    result = {}
    for link, item in raw_games():
        if link not in by_link:
            continue
        g = by_link[link]
        header = parse_headers(item["pgn"].partition("\n\n")[0])
        start = datetime.strptime(
            header["UTCDate"] + " " + header["UTCTime"], "%Y.%m.%d %H:%M:%S"
        ).replace(tzinfo=UTC)
        t = int(start.timestamp())
        if not t < item["end_time"] or item["time_class"] != g["time_class"]:
            raise ValueError("Bad start or time class")
        result[link] = dict(
            start=t,
            url=item["url"],
            players=names(item["pgn"]),
            tc=g["time_class"],
            ratings=[g["white_elo"], g["black_elo"]],
        )
    if len(result) != len(games):
        raise ValueError("Missing pregame timestamp")
    return result


def earlier(events, start, url):
    """A simultaneous finish or an ongoing game is never part of a profile."""
    stop = bisect_left(events, (start,))
    past = events[:stop]
    if any(item[1] == url for item in past):
        raise ValueError("Target precedes its own start")
    return past


def rating_profile(events):
    n = len(events)
    if not n:
        return [0.0] * len(RATING)
    recent = np.asarray([event[-1] for event in events[-20:]], dtype=float)
    shrink = n / (n + 20)
    return [np.log1p(n), (recent[-1] - recent[0]) * shrink / 100, recent.std() * shrink / 50]


def archive_features(info):
    users = defaultdict(list)
    for link, target in info.items():
        for side, name in enumerate(target["players"]):
            users[name, target["tc"]].append((link, side))
    events = defaultdict(dict)
    with (SOURCE / "pregame.archives.jsonl").open() as stream:
        for line in stream:
            entry = json.loads(line)
            name = entry["key"].rsplit(" ", 1)[0].lower()
            for url, end, tc, rating in entry["rows"]:
                key = name, tc
                if key not in users or not rating or not 0 < end < 1796083200:
                    continue
                if events[key].setdefault(url, (end, rating)) != (end, rating):
                    raise ValueError("Inconsistent archive entry")
    features = {}
    for key, rows in users.items():
        history = sorted((end, url, r) for url, (end, r) in events[key].items())
        for link, side in rows:
            target = info[link]
            past = earlier(history, target["start"], target["url"])
            rating = int(past[-1][-1]) if past else None
            features[link, side] = dict(
                archive=rating_profile(past),
                prior=rating,
                matches=rating == target["ratings"][side],
            )
    return features


def style(g):
    """Summarize clock use, tactical choices and sustained material leads."""
    board = chess.Board()
    captures, checks = [0, 0], [0, 0]
    advantage = [0, 0]
    led = [False, False]
    for i, san in enumerate(g["moves"]):
        side = i % 2
        material = sum(
            value * (len(board.pieces(kind, board.turn)) - len(board.pieces(kind, not board.turn)))
            for kind, value in enumerate([1, 3, 3, 5, 9], start=1)
        )
        if material >= 3 and advantage[side] >= 3:
            led[side] = True
        advantage[side] = material
        move = board.parse_san(san)
        captures[side] += board.is_capture(move)
        board.push(move)
        checks[side] += board.is_check()

    out = []
    base, inc = g["base_seconds"], g["increment"]
    for side in (0, 1):
        clocks = g["clock"][side::2]
        n = len(clocks)
        done = min(10, n)
        spent = max(0, base + inc * done - clocks[done - 1])
        pace = np.log1p(40 * spent / done / (base + 40 * inc))
        score = g["white_score"] if side == 0 else 1 - g["white_score"]
        out.append(
            [
                1.0,
                pace,
                float(min(clocks) < 10),
                float(g["termination"] == "Time forfeit" and score == 0),
                captures[side] / n,
                checks[side] / n,
                (1 - score) * led[side],
                score * led[1 - side],
            ]
        )
    return out


def style_events(info):
    until = defaultdict(int)
    for target in info.values():
        for player in target["players"]:
            key = player, target["tc"]
            until[key] = max(until[key], target["start"])
    events = defaultdict(list)
    seen = set()
    for source in ("all_seed_games", "opp_games"):
        with (SOURCE / f"{source}.jsonl").open() as stream:
            for line in stream:
                item = json.loads(line)
                url, end, tc = item["url"], item["end_time"], item["time_class"]
                if url in seen or not 0 < end < 1796083200:
                    continue
                seen.add(url)
                pair = names(item["pgn"])
                if _fit_player(pair[0]) != _fit_player(pair[1]):
                    continue
                keep = [i for i, name in enumerate(pair) if end < until.get((name, tc), 0)]
                if not keep:
                    continue
                pgn = normalise_pgn(item["pgn"])
                if not pgn:
                    continue
                h = parse_headers(pgn.partition("\n\n")[0])
                if (
                    ineligible_reason(h)
                    or "FEN" in h
                    or h.get("SetUp") == "1"
                    or not parse_time_control(h["TimeControl"])
                ):
                    continue
                g = parse(pgn)
                if not g:
                    continue
                stats = style(g)
                for i in keep:
                    events[pair[i], tc].append((end, url, stats[i]))
    return {k: sorted(v) for k, v in events.items()}


def metadata():
    return {
        p.name: digest(p)
        for p in [
            Path(__file__),
            SOURCE / "pregame.archives.jsonl",
            SOURCE / "pregame.json",
            *(
                SOURCE / f"{name}.jsonl"
                for name in ("strat_seed", "strat_opp", "all_seed_games", "opp_games")
            ),
        ]
    }


def prepare():
    info = targets(roster())
    profiles = archive_features(info)
    print("ratings", len(profiles), sum(p["matches"] for p in profiles.values()), flush=True)
    events = style_events(info)
    out = {}
    for link, target in info.items():
        pair = []
        for side, name in enumerate(target["players"]):
            prior = earlier(events.get((name, target["tc"]), []), target["start"], target["url"])
            past = prior[-20:]
            x = np.zeros(len(STYLE))
            if past:
                x = np.sum([event[2] for event in past], axis=0) / (len(past) + 10)
            pair.append(dict(**profiles[link, side], style=x.tolist(), n=len(prior)))
        out[link] = pair
    CACHE.parent.mkdir(parents=True, exist_ok=True)
    CACHE.write_text(json.dumps(dict(inputs=metadata(), features=out), allow_nan=False))
    print("with style", sum(any(v["n"] for v in pair) for pair in out.values()), flush=True)


def load():
    saved = json.loads(CACHE.read_text())
    if saved["inputs"] != metadata():
        raise ValueError("Stale player profiles")
    return saved["features"]


if __name__ == "__main__":
    prepare()
