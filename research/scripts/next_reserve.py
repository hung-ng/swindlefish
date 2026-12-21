"""Check the Chess.com score adjustments on separate v5 reserve players."""

import json
from collections import defaultdict
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime
from pathlib import Path

import polars as pl
from collect_chesscom import _LINK_RE
from next_chesscom import score
from next_chesscom_search import names, raw_games, selected
from next_profiles import earlier
from next_score import MODEL, paired, save
from rows_v6 import Search, parse, replay
from score_chesscom import normalise_pgn

from swindlefish.data.extract import parse_headers
from swindlefish.winprob.v5 import base_logits, design, enrich
from swindlefish.winprob.v61 import bounded, correction, logits

ROOT = Path("data/v5")
CUTOFF = 1796083200


def games():
    seen = {player for _, item in raw_games() for player in names(item["pgn"])}
    past = defaultdict(list)
    with (ROOT / "pregame.archives.jsonl").open() as stream:
        for line in stream:
            entry = json.loads(line)
            name = entry["key"].rsplit(" ", 1)[0].lower()
            for url, end, tc, rating in entry["rows"]:
                if rating and 0 < end < CUTOFF:
                    past[name, tc].append((end, url, rating))
    for history in past.values():
        history.sort()
    sites = set(
        pl.read_parquet(ROOT / "d12-single-h16-n100-fresh.parquet", columns=["site"])["site"]
    )
    eligible = []
    with (ROOT / "fresh.jsonl").open() as stream:
        for line in stream:
            item = json.loads(line)
            if item["end_time"] >= CUTOFF:
                continue
            pgn = item["pgn"]
            site = _LINK_RE.search(pgn)[1]
            if site not in sites:
                continue
            pair = names(pgn)
            if pair[0] == pair[1] or not seen.isdisjoint(pair):
                raise ValueError("Repeated reserve player")
            seen.update(pair)
            h = parse_headers(pgn.partition("\n\n")[0])
            t = datetime.strptime(h["UTCDate"] + " " + h["UTCTime"], "%Y.%m.%d %H:%M:%S")
            start = int(t.replace(tzinfo=UTC).timestamp())
            if start >= item["end_time"]:
                raise ValueError("Out of order")
            prior = [earlier(past[name, item["time_class"]], start, item["url"]) for name in pair]
            if not all(prior):
                continue
            g = parse(normalise_pgn(pgn))
            if not g:
                raise ValueError("Incomplete clock readings")
            eligible.append(
                dict(
                    g,
                    site=site,
                    white_elo=prior[0][-1][-1],
                    black_elo=prior[1][-1][-1],
                    termination="Normal",
                )
            )
    if len(sites) != 480 or len(eligible) != len({g["site"] for g in eligible}):
        raise ValueError("Unexpected sample")
    return eligible


def search(games):
    with Search(16) as sf:
        sf.send("setoption name Use NNUE value false")
        return [row for g in games for row in replay(g, sf, 12, 2, selected=selected(g))]


def run():
    sample = games()
    print(len(sample), "disjoint pairs", flush=True)
    with ThreadPoolExecutor(max_workers=5) as pool:
        batches = list(pool.map(search, [sample[i::5] for i in range(5)]))
    f = enrich(pl.DataFrame([r for batch in batches for r in batch], infer_schema_length=None))
    if len(sample) != f["site"].n_unique() or f["flagged"].any():
        raise ValueError("Different reserve games")
    settings = json.loads(Path("docs/next-chesscom.json").read_text())["calibration"]
    x = design(f, base_logits(MODEL["score"], f))
    z = x @ settings["weights"]
    pred = {
        "lichess": bounded(f, logits(MODEL, f)),
        "lichess_without_correction": bounded(f, x @ MODEL["lichess"]["score"]),
        "fresh": bounded(f, z),
        "fresh_with_correction": bounded(f, correction(f, z) @ settings["correction"]),
    }
    ref = score(f)
    save(
        "reserve",
        dict(
            games=len(sample),
            rows=len(f),
            vs_original={k: paired(f, ref, p) for k, p in pred.items()},
            fresh_vs_lichess=paired(f, pred["lichess"], pred["fresh"]),
        ),
    )


if __name__ == "__main__":
    run()
