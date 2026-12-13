"""Curve v4: collect rated live chess.com games for the off-site calibration check.

The app reviews chess.com games with a curve fitted only on Lichess, and passes
chess.com ratings straight in. This collects a sample to measure what that costs.

Players are drawn uniformly (seeded) from chess.com's public per-country player
lists, then up to `--per-player` rated standard games are taken from each player's
archive for the chosen months. Only `bullet`, `blitz` and `rapid` games are kept.

Steps (from the repo root):
    uv run python research/scripts/collect_chesscom.py players --out data/chesscom/players.json
    uv run python research/scripts/collect_chesscom.py games \
        --players data/chesscom/players.json --out data/chesscom/games.jsonl

`games` is resumable: players already in the output's sidecar are skipped.
`split` assigns each game to the fitting or judging half by player:
    uv run python research/scripts/collect_chesscom.py split \
        data/chesscom/strat_seed.jsonl data/chesscom/strat_opp.jsonl \
        --out data/chesscom/player_split.json
`pregame` recovers each player's rating before the game. chess.com publishes
post-game ratings, which carry the result; use these instead:
    uv run python research/scripts/collect_chesscom.py pregame \
        data/chesscom/strat_seed.jsonl data/chesscom/strat_opp.jsonl \
        --split data/chesscom/player_split.json --out data/chesscom/pregame.json
"""

from __future__ import annotations

import argparse
import hashlib
import json
import random
import re
import sys
import time
import urllib.error
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

API = "https://api.chess.com/pub"
# A generic client name: chess.com asks automated clients to identify themselves.
USER_AGENT = "swindlefish-research/0.1 (outcome-model calibration study)"

COUNTRIES = (
    "US",
    "IN",
    "GB",
    "DE",
    "FR",
    "BR",
    "ES",
    "IT",
    "PL",
    "NL",
    "TR",
    "PH",
    "ID",
    "MX",
    "AR",
    "CA",
    "AU",
    "EG",
    "NG",
    "UA",
    "SE",
    "PT",
    "CO",
    "VN",
    "ZA",
)
LIVE_CLASSES = {"bullet", "blitz", "rapid"}
DEFAULT_MONTHS = ("2026/11", "2026/10")


def get_json(url: str, *, retries: int = 6) -> dict | None:
    """GET a JSON document; None on 404/410. Backs off on 429 and server errors."""
    delay = 2.0
    for _ in range(retries):
        request = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
        try:
            with urllib.request.urlopen(request, timeout=60) as response:
                return json.load(response)
        except urllib.error.HTTPError as error:
            if error.code in (404, 410):
                return None
            if error.code != 429 and error.code < 500:
                raise
        except (urllib.error.URLError, TimeoutError):
            pass
        time.sleep(delay)
        delay = min(delay * 2, 60)
    raise RuntimeError(f"giving up on {url}")


def cmd_players(args: argparse.Namespace) -> int:
    rng = random.Random(args.seed)
    chosen: dict[str, list[str]] = {}
    for country in COUNTRIES:
        body = get_json(f"{API}/country/{country}/players") or {}
        players = sorted(body.get("players", []))
        take = min(args.per_country, len(players))
        chosen[country] = rng.sample(players, take)
        print(f"{country}: {len(players):,} listed, {take} drawn", file=sys.stderr)
        time.sleep(args.pause)
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(json.dumps({"seed": args.seed, "players": chosen}, indent=1))
    return 0


def cmd_games(args: argparse.Namespace) -> int:
    players = json.loads(args.players.read_text())["players"]
    order = [(c, u) for c in sorted(players) for u in players[c]]
    random.Random(args.seed).shuffle(order)

    done_path = args.out.with_suffix(".done")
    done = set(done_path.read_text().split()) if done_path.exists() else set()
    seen_urls: set[str] = set()
    if args.out.exists():
        for line in args.out.read_text().splitlines():
            seen_urls.add(json.loads(line)["url"])

    rng = random.Random(args.seed)
    kept_total = len(seen_urls)
    with args.out.open("a") as out, done_path.open("a") as done_file:
        for index, (country, username) in enumerate(order):
            if username in done:
                continue
            games: list[dict] = []
            for month in args.months:
                body = get_json(f"{API}/player/{username}/games/{month}")
                time.sleep(args.pause)
                for game in (body or {}).get("games", []):
                    if (
                        game.get("rules") == "chess"
                        and game.get("rated")
                        and game.get("time_class") in LIVE_CLASSES
                        and game.get("pgn")
                        and game.get("url") not in seen_urls
                    ):
                        games.append(game)
                if len(games) >= args.per_player:
                    break
            rng.shuffle(games)
            for game in games[: args.per_player]:
                seen_urls.add(game["url"])
                out.write(
                    json.dumps(
                        {
                            "url": game["url"],
                            "country_sampled": country,
                            "time_class": game["time_class"],
                            "time_control": game.get("time_control"),
                            "end_time": game.get("end_time"),
                            "pgn": game["pgn"],
                        }
                    )
                    + "\n"
                )
                kept_total += 1
            done_file.write(username + "\n")
            if index % 50 == 0:
                out.flush()
                done_file.flush()
                print(f"  {index:,}/{len(order):,} players, {kept_total:,} games", file=sys.stderr)
            if kept_total >= args.max_games:
                break
    print(f"kept {kept_total:,} games", file=sys.stderr)
    return 0


_PLAYER_RE = re.compile(r'^\[(White|Black) "([^"]+)"\]', re.MULTILINE)


def cmd_opponents(args: argparse.Namespace) -> int:
    """Second hop: draw players from the opponents met in the seed games.

    Seed players come from capped country lists of unknown order. Their opponents
    are met in proportion to how much they play, which is closer to the population
    behind a random rated game. Seed players themselves are excluded.
    """
    seeds = {
        u.lower()
        for users in json.loads(args.players.read_text())["players"].values()
        for u in users
    }
    opponents: set[str] = set()
    for line in args.games.read_text().splitlines():
        for _, name in _PLAYER_RE.findall(json.loads(line)["pgn"]):
            if name.lower() not in seeds:
                opponents.add(name.lower())
    pool = sorted(opponents)
    chosen = random.Random(args.seed).sample(pool, min(args.count, len(pool)))
    args.out.write_text(json.dumps({"seed": args.seed, "players": {"opp": chosen}}, indent=1))
    print(f"{len(pool):,} opponents, {len(chosen):,} drawn", file=sys.stderr)
    return 0


RATING_BANDS = (0, 800, 1200, 1600, 2000, 10_000)
_ELO_RE = re.compile(r'^\[(White|Black)Elo "(\d+)"\]', re.MULTILINE)


def cmd_stratify(args: argparse.Namespace) -> int:
    """Cap each average-rating band at `--per-band` games (seeded), across input files.

    Engine time is the cost of the check, and the low bands dominate any sample
    reached from chess.com's lists; capping keeps every strength represented.
    """
    by_band: dict[int, list[str]] = {}
    seen: set[str] = set()
    for path in args.inputs:
        for line in path.read_text().splitlines():
            item = json.loads(line)
            if item["url"] in seen:
                continue
            seen.add(item["url"])
            elos = [int(v) for _, v in _ELO_RE.findall(item["pgn"])]
            if len(elos) != 2:
                continue
            avg = sum(elos) / 2
            band = next(k for k in range(len(RATING_BANDS) - 1) if avg < RATING_BANDS[k + 1])
            by_band.setdefault(band, []).append(line)
    rng = random.Random(args.seed)
    with args.out.open("w") as out:
        for band in sorted(by_band):
            lines = by_band[band]
            rng.shuffle(lines)
            kept = lines[: args.per_band]
            out.writelines(line + "\n" for line in kept)
            low, high = RATING_BANDS[band], RATING_BANDS[band + 1]
            print(
                f"band {low}-{high}: {len(lines):,} available, {len(kept):,} kept", file=sys.stderr
            )
    return 0


_PLAYER_RE = re.compile(r'^\[(White|Black) "([^"]+)"\]', re.M)
_LINK_RE = re.compile(r'^\[Link "([^"]+)"\]', re.M)


def _fit_player(name: str) -> bool:
    return int(hashlib.sha256(name.lower().encode()).hexdigest()[:8], 16) / 2**32 < 0.5


def cmd_split(args: argparse.Namespace) -> int:
    """Split games by player, keyed by the PGN `Link` header that rows carry as `site`.

    Each username hashes to the fitting or the judging half. A game goes to a half
    when both its players do; games across halves are left out, so a model that
    learns a player's habits on the fitting half is never judged on that player.
    """
    split: dict[str, str] = {}
    cross = 0
    for path in args.inputs:
        for line in path.read_text().splitlines():
            pgn = json.loads(line)["pgn"]
            names = dict(_PLAYER_RE.findall(pgn))
            link = _LINK_RE.search(pgn)
            if link is None or len(names) != 2:
                continue
            white, black = _fit_player(names["White"]), _fit_player(names["Black"])
            if white == black:
                split[link.group(1)] = "fit" if white else "test"
            else:
                cross += 1
    args.out.write_text(json.dumps(split))
    fit = sum(v == "fit" for v in split.values())
    print(f"fit {fit:,}, test {len(split) - fit:,}, across halves {cross:,}", file=sys.stderr)
    return 0


def _fetch_archive(username: str, month: str) -> list:
    """A player's rated standard games in one month: [url, end_time, time_class, rating]."""
    body = get_json(f"{API}/player/{username}/games/{month}") or {}
    rows = []
    for game in body.get("games", []):
        if game.get("rules") != "chess" or not game.get("rated"):
            continue
        side = "white" if game["white"]["username"].lower() == username.lower() else "black"
        rows.append(
            [game["url"], game.get("end_time", 0), game.get("time_class"), game[side].get("rating")]
        )
    return rows


def _prefetch(keys: list[tuple[str, str]], cache: dict, cache_file, workers: int) -> None:
    """Fetch every (username, month) archive not yet cached, `workers` at a time."""
    todo = sorted({(n.lower(), m) for n, m in keys if f"{n.lower()} {m}" not in cache})
    with ThreadPoolExecutor(max_workers=workers) as pool:
        fetched = pool.map(lambda k: _fetch_archive(*k), todo)
        for done, ((name, month), rows) in enumerate(zip(todo, fetched, strict=True)):
            key = f"{name} {month}"
            cache[key] = rows
            cache_file.write(json.dumps({"key": key, "rows": rows}) + "\n")
            cache_file.flush()
            if done % 200 == 0:
                print(f"  {done:,}/{len(todo):,} archives fetched", file=sys.stderr)


def _previous_month(month: str) -> str:
    year, mon = (int(v) for v in month.split("/"))
    return f"{year - 1}/12" if mon == 1 else f"{year}/{mon - 1:02d}"


def cmd_pregame(args: argparse.Namespace) -> int:
    """Each player's rating before the game, from the game before it in their archive.

    A PGN's `WhiteElo` and `BlackElo` (like the API's `rating`) are the ratings
    after the game, so they carry its result. The rating a player brought into a
    game is the one they left their previous rated game in the same time class
    with. Null when no earlier game exists in that month or the one before.

    Resumable: fetched archives are cached as JSON lines next to the output. The
    judging half is fetched first, so a partial run still covers it.
    """
    split = json.loads(args.split.read_text()) if args.split else None
    cache_path = args.out.with_suffix(".archives.jsonl")
    cache: dict = {}
    if cache_path.exists():
        for line in cache_path.read_text().splitlines():
            item = json.loads(line)
            cache[item["key"]] = item["rows"]

    items = []
    for path in args.inputs:
        for line in path.read_text().splitlines():
            item = json.loads(line)
            link = _LINK_RE.search(item["pgn"])
            names = dict(_PLAYER_RE.findall(item["pgn"]))
            if link is None or len(names) != 2:
                continue
            half = split.get(link.group(1)) if split is not None else "test"
            if half not in ("fit", "test"):
                continue
            month = time.strftime("%Y/%m", time.gmtime(item["end_time"]))
            items.append((half, link.group(1), names, month, item))

    def rows_for(name: str, month: str, time_class: str) -> list:
        rows = cache.get(f"{name.lower()} {month}", [])
        return sorted((r for r in rows if r[2] == time_class), key=lambda r: r[1])

    out: dict = {}
    found = missing = 0
    with cache_path.open("a") as cache_file:
        for half in ("test", "fit"):
            batch = [t for t in items if t[0] == half]
            keys = [(n, t[3]) for t in batch for n in t[2].values()]
            _prefetch(keys, cache, cache_file, args.workers)
            # A game that opens a player's month needs the month before.
            earlier = []
            for _, _, names, month, item in batch:
                for name in names.values():
                    urls = [r[0] for r in rows_for(name, month, item["time_class"])]
                    if urls and urls[0] == item["url"]:
                        earlier.append((name, _previous_month(month)))
            _prefetch(earlier, cache, cache_file, args.workers)
            for _, link, names, month, item in batch:
                entry: dict = {"half": half}
                for side, name in (("white", names["White"]), ("black", names["Black"])):
                    rows = rows_for(name, month, item["time_class"])
                    urls = [r[0] for r in rows]
                    pre = None
                    if item["url"] in urls:
                        position = urls.index(item["url"])
                        entry[f"{side}_post"] = rows[position][3]
                        if position > 0:
                            pre = rows[position - 1][3]
                        else:
                            before = rows_for(name, _previous_month(month), item["time_class"])
                            pre = before[-1][3] if before else None
                    entry[side] = pre
                    found += pre is not None
                    missing += pre is None
                out[link] = entry
            args.out.write_text(json.dumps(out))
            print(f"{half}: {len(batch):,} games written", file=sys.stderr)
    print(
        f"{len(out):,} games; pre-game rating found {found:,}, missing {missing:,}", file=sys.stderr
    )
    return 0


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    sub = parser.add_subparsers(dest="cmd", required=True)
    p = sub.add_parser("players")
    p.add_argument("--out", type=Path, required=True)
    p.add_argument("--per-country", type=int, default=600)
    p.add_argument("--seed", type=int, default=0)
    p.add_argument("--pause", type=float, default=1.0)
    g = sub.add_parser("games")
    g.add_argument("--players", type=Path, required=True)
    g.add_argument("--out", type=Path, required=True)
    g.add_argument("--months", nargs="+", default=list(DEFAULT_MONTHS))
    g.add_argument("--per-player", type=int, default=10)
    g.add_argument("--max-games", type=int, default=40_000)
    g.add_argument("--seed", type=int, default=0)
    g.add_argument("--pause", type=float, default=0.15)
    o = sub.add_parser("opponents")
    o.add_argument("--players", type=Path, required=True)
    o.add_argument("--games", type=Path, required=True)
    o.add_argument("--out", type=Path, required=True)
    o.add_argument("--count", type=int, default=6000)
    o.add_argument("--seed", type=int, default=0)
    st = sub.add_parser("stratify")
    st.add_argument("inputs", type=Path, nargs="+")
    st.add_argument("--out", type=Path, required=True)
    st.add_argument("--per-band", type=int, default=4000)
    st.add_argument("--seed", type=int, default=0)
    sp = sub.add_parser("split")
    sp.add_argument("inputs", type=Path, nargs="+")
    sp.add_argument("--out", type=Path, required=True)
    pg = sub.add_parser("pregame")
    pg.add_argument("inputs", type=Path, nargs="+")
    pg.add_argument("--split", type=Path, default=None)
    pg.add_argument("--out", type=Path, required=True)
    pg.add_argument("--workers", type=int, default=4)
    args = parser.parse_args()
    commands = {
        "players": cmd_players,
        "games": cmd_games,
        "opponents": cmd_opponents,
        "stratify": cmd_stratify,
        "split": cmd_split,
        "pregame": cmd_pregame,
    }
    return commands[args.cmd](args)


if __name__ == "__main__":
    raise SystemExit(main())
