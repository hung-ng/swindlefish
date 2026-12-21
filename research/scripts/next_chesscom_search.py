"""Rebuild the ADR 026 Chess.com sample without using any recorded evaluation."""

import argparse
import hashlib
import json
from concurrent.futures import ThreadPoolExecutor
from functools import lru_cache
from pathlib import Path

import polars as pl
from collect_chesscom import _LINK_RE, _PLAYER_RE, _fit_player
from rows_v6 import ENGINE, Search, replay

from swindlefish.winprob.history import sample_plies

SOURCE = Path("data/chesscom")
ROOT = Path("data/next/chesscom")
SIZE = 50


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def names(pgn):
    pair = dict(_PLAYER_RE.findall(pgn))
    return pair["White"].lower(), pair["Black"].lower()


def raw_games():
    for group in ("strat_seed", "strat_opp"):
        with (SOURCE / (group + ".jsonl")).open() as stream:
            for line in stream:
                item = json.loads(line)
                yield _LINK_RE.search(item["pgn"])[1], item


def roster():
    # Read the historical roster, moves and clocks. Recompute even the opening scores.
    columns = [
        "site",
        "moves",
        "clock",
        "white_score",
        "white_title",
        "black_title",
        "base_seconds",
        "increment",
        "time_class",
    ]
    old = pl.read_parquet(sorted(SOURCE.glob("scored*/*.parquet")), columns=columns)
    ratings = json.loads((SOURCE / "pregame.json").read_text())
    halves = json.loads((SOURCE / "player_split.json").read_text())
    sites = {g["site"]: g for g in old.iter_rows(named=True)}
    if len(sites) != 17898 or len(old) != len(sites):
        raise ValueError("Wrong historical roster")
    games = []
    players = {"fit": set(), "test": set()}
    for site, item in raw_games():
        r = ratings.get(site, {})
        if site not in sites or not r.get("white") or not r.get("black"):
            continue
        pair = names(item["pgn"])
        half = halves[site]
        if any(_fit_player(n) != (half == "fit") for n in pair) or half != r["half"]:
            raise ValueError("Player split mismatch")
        players[half].update(pair)
        game = sites[site]
        if item["end_time"] >= 1796083200 or len(game["moves"]) != len(game["clock"]):
            raise ValueError("Invalid month or clocks")
        # This study scores only positions where a move was played.
        games.append(
            dict(
                **game,
                white_elo=r["white"],
                black_elo=r["black"],
                tagged=False,
                termination="Normal",
                half=half,
            )
        )
    if (
        len(games) != 8650
        or len({g["site"] for g in games}) != len(games)
        or sum(g["half"] == "test" for g in games) != 4341
        or not players["fit"].isdisjoint(players["test"])
    ):
        raise ValueError("Unexpected split or repeated game")
    return sorted(games, key=lambda g: (g["half"] == "fit", g["site"]))


def selected(g):
    return sample_plies(list(range(1, len(g["moves"]))), site=g["site"], n=8, seed=0)


def manifest(games):
    paths = [
        Path(__file__),
        Path("research/scripts/rows_v6.py"),
        Path("research/swindlefish/winprob/history.py"),
        ENGINE,
    ]
    return dict(
        games=len(games),
        roster=hashlib.sha256(json.dumps(games, sort_keys=True).encode()).hexdigest(),
        hashes={str(p): digest(p) for p in paths},
        depth=12,
        hash_mb=16,
        threads=1,
        nnue=False,
    )


def parts(games):
    for i in range(0, len(games), SIZE):
        yield ROOT / f"{i:05d}.parquet", games[i : i + SIZE]


def verify(path, games):
    if digest(path) != path.with_suffix(".sha256").read_text():
        raise ValueError("Corrupt search output")
    ids = pl.read_parquet(path, columns=["site", "ply_index", "half"])
    if ids.rows() != [(g["site"], p, g["half"]) for g in games for p in selected(g)]:
        raise ValueError("Misaligned Chess.com turns")


def search(workers):
    games = roster()
    ROOT.mkdir(parents=True, exist_ok=True)
    meta = manifest(games)
    stamp = ROOT / "manifest.json"
    if stamp.exists():
        if json.loads(stamp.read_text()) != meta:
            raise ValueError("Different roster or search code")
    elif any(ROOT.iterdir()):
        raise ValueError("Unversioned search")
    stamp.write_text(json.dumps(meta, indent=2))
    work = iter(parts(games))
    print(len(games), "games", sum(len(selected(g)) for g in games), "turns", flush=True)

    def lane():
        with Search(16) as sf:
            sf.send("setoption name Use NNUE value false")
            sf.evaluate = lru_cache(24000)(sf.evaluate)
            for path, batch in work:
                if not path.with_suffix(".sha256").exists():
                    records = []
                    for g in batch:
                        for r in replay(g, sf, 12, 10, selected=selected(g)):
                            records.append(dict(**r, half=g["half"], time_class=g["time_class"]))
                    tmp = path.with_suffix(".partial")
                    pl.DataFrame(records, infer_schema_length=None).write_parquet(tmp)
                    tmp.replace(path)
                    path.with_suffix(".sha256").write_text(digest(path))
                verify(path, batch)
                print(path.name, flush=True)

    with ThreadPoolExecutor(max_workers=workers) as pool:
        jobs = [pool.submit(lane) for _ in range(workers)]
        for job in jobs:
            job.result()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--workers", type=int, default=5, choices=range(1, 9))
    search(parser.parse_args().workers)
