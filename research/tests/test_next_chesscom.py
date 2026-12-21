import json
import sys
from pathlib import Path

import polars as pl
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import next_chesscom as transfer
import next_profiles as profiles
import next_reserve as reserve


def test_profiles_exclude_overlapping_and_equal_time_finishes():
    items = [(3, "x", 1100), (4, "y", 1110), (5, "z", 1120)]
    assert profiles.earlier(items, 4, "z") == items[:1]
    with pytest.raises(ValueError, match="Target"):
        profiles.earlier(items, 5, "y")
    corrected = transfer.as_of(
        {"g": {"white": 1110, "black": 1000}}, {"g": [{"prior": 1100}, {"prior": 1000}]}
    )
    assert corrected["g"]["white"] == 1100


def test_profile_differences_follow_side_to_move_with_shuffled_games():
    f = pl.DataFrame(
        {
            "site": ["a", "a", "b", "b"],
            "ply_index": [2, 3, 1, 2],
            "time_class": ["bullet"] * 4,
            "level": [1510] * 4,
        }
    )

    def vector(x):
        return {"archive": [x, 0, 0], "style": [0] * len(profiles.STYLE)}

    data = {"a": [vector(1), vector(3)], "b": [vector(4), vector(0)]}
    raw = transfer.profiles_for(f, data)[:, 0]
    assert raw.tolist() == [-2, 2, -4, 4]
    players = {"a": ("p1", "p2"), "b": ("p3", "p4")}
    donors = transfer.earlier_donors(f, players, {"a": 5, "b": 3})
    assert donors == {"a": "b"}
    shuffled = transfer.profiles_for(f, data, donors=donors)[:, 0]
    assert shuffled.tolist() == [4, -4, 0, 0]
    assert not transfer.earlier_donors(f, players, {"a": 3, "b": 3})
    players["a"] = ("p1", "p4")
    assert not transfer.earlier_donors(f, players, {"a": 5, "b": 3})


def test_style_uses_completed_game_for_each_color():
    g = dict(
        moves=["e4", "d5", "exd5", "Qxd5", "Bb5+"],
        clock=[19, 19, 16, 9, 14],
        white_score=1,
        termination="Time forfeit",
        base_seconds=20,
        increment=0,
    )
    white, black = profiles.style(g)
    assert white[2:4] == [0, 0] and black[2:4] == [1, 1]
    assert white[4:6] == [1 / 3, 1 / 3] and black[4:6] == [0.5, 0]


def test_reserve_reads_only_ratings_known_at_start_and_rejects_overlap(tmp_path, monkeypatch):
    monkeypatch.setattr(reserve, "ROOT", tmp_path)
    monkeypatch.setattr(reserve, "raw_games", lambda: [])
    pl.DataFrame({"site": [f"game-{i}" for i in range(480)]}).write_parquet(
        tmp_path / "d12-single-h16-n100-fresh.parquet"
    )
    start = reserve.CUTOFF - 86400
    pgn = """[Event "Rated Blitz"]
[Site "Test"]
[White "W"]
[Black "B"]
[WhiteElo "1300"]
[BlackElo "1400"]
[Result "1-0"]
[UTCDate "2026.11.30"]
[UTCTime "00:00:00"]
[TimeControl "180+0"]
[Termination "W won by resignation"]
[Link "game-1"]

1. e4 { [%clk 0:02:58] } e5 { [%clk 0:02:57] } 1-0
"""
    item = dict(pgn=pgn, url="game-1", time_class="blitz", end_time=start + 20)
    path = tmp_path / "fresh.jsonl"
    path.write_text(json.dumps(item) + "\n" + json.dumps({"end_time": reserve.CUTOFF}) + "\n")
    with (tmp_path / "pregame.archives.jsonl").open("w") as out:
        for name, rating in [("w", 1290), ("b", 1410)]:
            rows = [
                ["prior", start - 1, "blitz", rating],
                ["overlap", start, "blitz", 1600],
                ["game-1", start + 20, "blitz", 1670],
                ["other-class", start - 1, "rapid", 1900],
            ]
            print(json.dumps(dict(key=name + " 2026/11", rows=rows)), file=out)
    (game,) = reserve.games()
    assert (game["white_elo"], game["black_elo"]) == (1290, 1410)
    monkeypatch.setattr(reserve, "raw_games", lambda: [("existing", item)])
    with pytest.raises(ValueError, match="Repeated reserve"):
        reserve.games()
