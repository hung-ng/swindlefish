"""Reserve unseen players, then reconstruct pregame ratings before Stockfish evaluation."""

import argparse
import json
from dataclasses import asdict
from pathlib import Path

from collect_chesscom import _LINK_RE, _PLAYER_RE
from sample_v5 import ROOT, group_id
from score_chesscom import normalise_pgn

from swindlefish.data.games import extract_game

ARCHIVE = Path("data/chesscom")
SELECTED = ROOT / "fresh.jsonl"


def players(game):
    return {v.lower() for _, v in _PLAYER_RE.findall(game["pgn"])}


def reserve(count):
    ROOT.mkdir(parents=True, exist_ok=True)
    used = set()
    for name in ["strat_seed", "strat_opp"]:
        for line in (ARCHIVE / f"{name}.jsonl").open():
            used.update(players(json.loads(line)))
    candidates = {}
    for name in ["all_seed_games", "opp_games"]:
        for line in (ARCHIVE / f"{name}.jsonl").open():
            item = json.loads(line)
            if players(item).isdisjoint(used):
                candidates[item["url"]] = item
    kept = 0
    with SELECTED.open("w") as out:
        for url in sorted(candidates, key=group_id):
            game = candidates[url]
            ids = players(game)
            if len(ids) != 2 or not ids.isdisjoint(used):
                continue
            pgn = normalise_pgn(game["pgn"])
            if not pgn or not extract_game(pgn, require_eval=False):
                continue
            used.update(ids)
            out.write(json.dumps(game) + "\n")
            kept += 1
            if kept == count:
                break
    if kept != count:
        raise ValueError(f"Only {kept} eligible player pairs")
    print("Reserved", kept, "games with no recurring players")


def prepare():
    pre = json.loads((ROOT / "pregame.json").read_text())
    rows = []
    for line in SELECTED.open():
        game = json.loads(line)
        link = _LINK_RE.search(game["pgn"])[1]
        ratings = pre.get(link, {})
        if not ratings.get("white") or not ratings.get("black"):
            continue
        record = extract_game(normalise_pgn(game["pgn"]), require_eval=False)
        assert record.site == link
        row = asdict(record)
        row.update(
            month="fresh", white_elo=ratings["white"], black_elo=ratings["black"], tagged=False
        )
        rows.append(row)
    print("Recovered", len(rows), "pairs of pregame ratings")
    if not rows:
        raise ValueError("No ratings")
    (ROOT / "raw").mkdir(exist_ok=True)
    for index in range(8):
        path = ROOT / "raw" / f"fresh-{index}.jsonl"
        path.write_text("".join(json.dumps(r) + "\n" for r in rows[index::8]))


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("mode", choices=["reserve", "prepare"])
    p.add_argument("--count", type=int, default=500)
    a = p.parse_args()
    if a.mode == "reserve":
        reserve(a.count)
    else:
        prepare()
