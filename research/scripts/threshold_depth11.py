"""Recheck only the disputed ten-point grade decisions with deeper NNUE searches."""

import json
from concurrent.futures import ThreadPoolExecutor

from label_replay_v62 import read
from rows_v6 import Search
from search_depth11 import ROOT, boards, convert, roster, search, sha


def disputed(first, second):
    return [
        i
        for i, (a, b) in enumerate(zip(first, second, strict=True))
        if i and a["own"] and (a["cost"] > 0.1) != (b["cost"] > 0.1)
    ]


def verify(job):
    name = job["id"] + ".json"
    a, b = [read(ROOT / (key + "-replay") / name)["rows"] for key in ("nnue", "fast")]
    ids = disputed(a, b)
    if not ids:
        return None
    states = list(boards(job))
    cases = []
    with Search(16) as engine:
        engine.send("setoption name Use NNUE value true")
        for i in ids:
            moves = []
            for j, expected in [(i, 20), (i + 1, 1)]:
                fen, width, legal, _ = states[j]
                if width != expected:
                    raise ValueError("Wrong decision")
                result, _ = search(engine, fen, width, "nnue", legal, depth=14)
                moves.append(convert(result))
            cases.append(dict(index=i, moves=moves, costs=[a[i]["cost"], b[i]["cost"]]))
    return dict(name=name, cases=cases)


if __name__ == "__main__":
    jobs, manifest = roster()
    if manifest != read(ROOT / "manifest.json"):
        raise ValueError("Different sample")
    with ThreadPoolExecutor(max_workers=6) as pool:
        games = [g for g in pool.map(verify, jobs) if g]
    total = sum(len(g["cases"]) for g in games)
    print(len(games), total)
    (ROOT / "depth14.json").write_text(json.dumps(dict(study=sha(manifest), games=games)))
