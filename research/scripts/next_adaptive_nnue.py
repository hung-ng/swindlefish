"""Check the same classical searches against a different evaluator on 128 games."""

import json
from concurrent.futures import ThreadPoolExecutor

from browser_nnue_v61 import DIGEST, NET
from next_adaptive import ROOT, positions, roster
from rows_v6 import ENGINE, Search
from sample_v6 import WINDOWS
from score_replay_v62 import digest
from search_depth11 import convert, search, sha

FOLDER = ROOT / "nnue"
DEPTH = 15


def subset(jobs):
    # One game from every group of four in each window.
    return [j for j in jobs if (int(j["id"]) // WINDOWS) % 4 == 0]


def settings(meta):
    if digest(ENGINE.parent / NET) != DIGEST:
        raise ValueError("Unexpected NNUE file")
    return dict(primary=sha(meta), network=DIGEST, depth=DEPTH)


def main():
    jobs, meta = roster()
    stamp = settings(meta)
    if json.loads((ROOT / "manifest.json").read_text()) != meta:
        raise ValueError("Different primary sample")
    FOLDER.mkdir(exist_ok=True)
    queue = iter(subset(jobs))

    def lane():
        with Search(16) as engine:
            engine.set_option("Use NNUE", "true")
            for job in queue:
                path = FOLDER / (job["id"] + ".json")
                if path.exists():
                    if json.loads(path.read_text())["study"] != stamp:
                        raise ValueError("Unmatched NNUE study")
                    continue
                states = positions(job)
                rows = []
                for _, fen, legal in states:
                    lines, _ = search(engine, fen, 1, "nnue", legal, depth=DEPTH)
                    move, cp, _ = convert(lines)[0]
                    rows.append(dict(move=move, cp=[cp]))
                result = dict(study=stamp, boards=sha([b[1] for b in states]), rows=rows)
                temp = path.with_suffix(".partial")
                temp.write_text(json.dumps(result))
                temp.replace(path)
                print(job["id"], len(rows), flush=True)

    with ThreadPoolExecutor(max_workers=2) as pool:
        for task in [pool.submit(lane) for _ in range(2)]:
            task.result()


if __name__ == "__main__":
    main()
