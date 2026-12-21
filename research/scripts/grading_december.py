"""Freeze or evaluate the selected grading model. Only 'december' accesses the archive."""

from __future__ import annotations

import argparse
import urllib.request
from itertools import islice
from pathlib import Path

import polars as pl
import zstandard as zstd
from extract_games import MONTH_SOURCE_TEMPLATE
from fit_v3_gates import WORST_DECILE_BAR_PP
from grading_calibration import PLAN as CALIBRATION
from grading_calibration import SELECTION, adjust, choose
from grading_replay import replay, sources
from grading_score import NOVEMBER, collect, promote, save, summarize
from grading_search import PLAN, ROOT, november, run
from label_replay_v62 import read
from replay_v62 import sample
from rows_v6 import ENGINE
from sample_v6 import WINDOWS
from sample_v6 import choose as eligible
from sample_v6 import read as read_window
from sample_v61 import PHASE
from score_replay_v62 import digest

from swindlefish.data.extract import parse_headers
from swindlefish.data.windows import open_windows

MONTH = "2026-12"
ARCHIVE = MONTH_SOURCE_TEMPLATE.format(month=MONTH)
INDEX = "https://database.lichess.org/standard/list.txt"
PROTOCOL = Path("docs/grading-december.md")
FREEZE = Path("docs/grading-freeze.json")
OUT = ROOT / "december-result.json"


def candidate():
    selection = read(SELECTION)
    result = read(NOVEMBER)
    if (
        result["protocol"] != digest(PLAN)
        or result["selection"] != digest(SELECTION)
        or selection["protocol"] != digest(CALIBRATION)
        or selection["model"] != digest(Path("app/src/model/modelV61.json"))
        or selection["selected"] != choose(selection["october"])
        or result["reference"]["games"] != 2000
        or result["reference"]["turns"] != 131212
    ):
        raise ValueError("Incomplete or changed selection evidence")
    selected = promote(result["trials"], selection["selected"])
    if selected != result["selected"]:
        raise ValueError("Candidate differs from the predeclared rule")
    return dict(adjustment=selected, parameters=selection["params"][selected])


def inputs():
    scripts = Path("research/scripts")
    paths = [
        PROTOCOL,
        PLAN,
        CALIBRATION,
        SELECTION,
        NOVEMBER,
        Path("app/.env.trial"),
        Path("uv.lock"),
        ENGINE,
        *scripts.glob("grading_*.py"),
        *(
            scripts / (name + ".py")
            for name in (
                "replay_v62",
                "rows_v6",
                "sample_v6",
                "sample_v61",
                "search_depth11",
                "mistake_rows",
                "label_replay_v62",
                "score_depth11",
                "score_replay_v62",
                "fit_v3_gates",
                "validate_v5",
                "extract_games",
            )
        ),
        *(
            Path("research/swindlefish") / (name + ".py")
            for name in (
                "data/extract",
                "data/windows",
                "data/games",
                "engines/base",
                "winprob/fit",
                "winprob/baselines",
                "winprob/mistake",
                "winprob/history",
            )
        ),
    ]
    return sources() | {str(p): digest(p) for p in sorted(paths)}


def lock():
    return dict(
        month=MONTH,
        source=ARCHIVE,
        windows=WINDOWS,
        phase=PHASE,
        per_window=250,
        first_eligible_index=548,
        curve="v6.1",
        evaluator="classical",
        depth=12,
        candidate=candidate(),
        files=inputs(),
    )


def verify():
    saved = read(FREEZE)
    if saved != lock():
        raise ValueError("Frozen candidate, engine or study changed")
    return saved["candidate"]


def download(folder):
    stamp = folder / "source.json"
    if stamp.exists():
        manifest = read(stamp)
        if manifest["source"] != ARCHIVE or manifest["phase"] != PHASE:
            raise ValueError("Wrong archive")
        for i in range(WINDOWS):
            path = folder / f"{MONTH}-{i}.zst"
            if digest(path) != manifest["files"][path.name]:
                raise ValueError("Corrupted holdout window")
        return
    with urllib.request.urlopen(INDEX, timeout=30) as response:
        if ARCHIVE not in response.read().decode().splitlines():
            raise SystemExit("December is unavailable. No games were read.")
    folder.mkdir(parents=True, exist_ok=True)
    files = {}
    for window in open_windows(
        ARCHIVE,
        n_windows=WINDOWS,
        workers=3,
        phase=PHASE,
        frames=1,
        fetch_bytes=10_000_000,
    ):
        path = folder / f"{MONTH}-{window.index}.zst"
        picks = list(islice(eligible(window.games), 4250))
        if len(picks) < 798:
            raise ValueError("Incomplete window")
        data = zstd.ZstdCompressor(level=2).compress("\0".join(picks).encode())
        tmp = path.with_suffix(".partial")
        tmp.write_bytes(data)
        tmp.replace(path)
        files[path.name] = digest(path)
    if len(files) != WINDOWS:
        raise ValueError("Incomplete archive")
    save(stamp, dict(source=ARCHIVE, phase=PHASE, files=files))


def roster():
    folder = ROOT / "windows"
    download(folder)
    games = sample(250, offset=48, source=ROOT, month=MONTH)
    expected = MONTH.replace("-", ".") + "."
    for i in range(WINDOWS):
        sites = {g["site"] for g in games if g["window"] == i}
        for pgn in read_window(folder / f"{MONTH}-{i}.zst"):
            header = parse_headers(pgn.partition("\n\n")[0])
            if header["Site"] in sites and header.get("UTCDate", "").startswith(expected):
                sites.remove(header["Site"])
        if sites:
            raise ValueError("Unexpected month in the holdout")
    return games


def checks(result):
    refs = result["disagreement"]
    return dict(
        game_loss=bool(result["per_game"]["v2"]["ci"][1] < 0),
        calibration=bool(result["models"]["played"]["worst_pp"] <= WORST_DECILE_BAR_PP),
        lichess=refs["lichess"]["pass"],
        stockfish_wdl=refs["stockfish_wdl"]["pass"],
    )


def evaluate(games, folder, plan, selected):
    f = collect(games, folder, plan)
    if len(games) != 2000 or f["window"].n_unique() != 8:
        raise ValueError("Expected eight windows and 2,000 games")
    p = adjust(f, f["played"].to_numpy(), selected["adjustment"], selected["parameters"])
    report = summarize(f.with_columns(pl.Series("played", p)))
    gates = checks(report)
    return dict(
        candidate=selected,
        gates=gates,
        passed=all(gates.values()),
        sample=read(folder / "manifest.json")["sample"],
        scores=report,
    )


def december(workers):
    if OUT.exists():
        raise FileExistsError("The December decision already exists")
    selected = verify()
    games = roster()
    folder = ROOT / "december"
    run(games, folder, workers, PROTOCOL)
    replay(games, folder, PROTOCOL)
    result = evaluate(games, folder, PROTOCOL, selected)
    verify()
    save(OUT, dict(month=MONTH, freeze=digest(FREEZE), **result))
    print(result["gates"], "passed", result["passed"])


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("mode", choices=["freeze", "verify", "rehearse", "december"])
    parser.add_argument("--workers", type=int, default=6, choices=range(1, 11))
    args = parser.parse_args()
    if args.mode == "freeze":
        save(FREEZE, lock())
        print("Frozen", verify())
    elif args.mode == "verify":
        print("Verified", verify())
    elif args.mode == "rehearse":
        result = evaluate(november(), ROOT / "november", PLAN, verify())
        save(ROOT / "rehearsal.json", dict(month="2026-11", **result))
        print("November rehearsal only", result["gates"])
    else:
        december(args.workers)


if __name__ == "__main__":
    main()
