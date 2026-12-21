"""Build chronological human decision samples using existing Stockfish searches."""

import hashlib
import json
from collections import Counter, deque
from pathlib import Path

import chess
from replay_v62 import public, sample
from rows_v6 import parse
from sample_v6 import ROOT, WINDOWS, key, read
from search_depth11 import sha

OUT = Path("data/next/policy")
NOV = Path("data/grading/november")
SPLITS = ("september", "october", "november")


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def identity(site):
    # Lichess uses both /game/ID and /ID.
    return key(site.rstrip("/").split("/")[-1][:8]).hex()


def decision(game, ply, board, history, lines):
    """Capture the position before the target. Both clocks refer to completed turns."""
    side = ply % 2
    legal = sorted(m.uci() for m in board.legal_moves)
    candidates = [entry[0] for entry in lines]
    if lines and (
        len(set(candidates)) != min(20, len(legal))
        or len(set(candidates)) != len(candidates)
        or not set(candidates).issubset(legal)
    ):
        raise ValueError("Invalid Stockfish set")
    base = game["base_seconds"]
    elos = game["white_elo"], game["black_elo"]
    context = dict(
        history=list(history),
        stm=elos[side],
        opp=elos[1 - side],
        clock=game["clock"][ply - 2] if ply > 1 else game["starts"][side],
        other=game["clock"][ply - 1],
        base=base,
        inc=game["increment"],
        ply=ply,
        moves=legal,
    )
    if min(context["clock"], context["other"]) < 0:
        raise ValueError("Negative clock")
    return dict(
        x=context,
        played=board.parse_san(game["moves"][ply]).uci(),
        sf=candidates,
    )


def replay(game, selected):
    """Only the last eight pre-move positions enter the Maia-3 history."""
    board = chess.Board()
    history = deque(maxlen=8)
    for ply in range(max(selected) + 1):
        history.append(board.fen())
        if ply in selected and board.legal_moves.count() > 1:
            yield decision(game, ply, board, history, selected[ply])
        board.push_san(game["moves"][ply])


def early(split, stats):
    fit = split == "september"
    month = "2026-09" if fit else "2026-10"
    for window in range(WINDOWS):
        if not fit:
            path = ROOT / "mistakes" / f"test-{month}-{window}.jsonl"
            reference = {r["site"]: r for r in map(json.loads, path.read_text().splitlines())}
            if len(reference) != 400:
                raise ValueError("Missing October sample")
        count = 0
        for raw in read(ROOT / "windows" / f"{month}-{window}.zst"):
            g = parse(raw)
            if not g or (not fit and g["site"] not in reference):
                continue
            seed = int.from_bytes(key("risk:" + g["site"])[:8], "big")
            ply = 1 + seed % (len(g["moves"]) - 1)
            lines = [] if fit else reference[g["site"]]["moves"]
            row = next(replay(g, {ply: lines}), None)
            if not row:
                stats["forced"] += 1
                continue
            if not fit:
                cached = reference[g["site"]]
                if (ply, row["x"]["history"][-1], row["played"]) != (
                    cached["ply"],
                    cached["fen"],
                    cached["played"],
                ):
                    raise ValueError("October position mismatch")
            count += 1
            yield identity(g["site"]), [row]
            if count == (3000 if fit else 400):
                break
        else:
            raise ValueError("Insufficient games")


def november(stats):
    jobs = sample(250, offset=48)
    manifest = json.loads((NOV / "manifest.json").read_bytes())
    if (sha(jobs), 12, "classical") != (
        manifest["sample"],
        manifest["depth"],
        manifest["evaluator"],
    ):
        raise ValueError("November manifest mismatch")
    for job in jobs:
        saved = json.loads((NOV / (job["id"] + ".json")).read_bytes())
        if saved["game"] != sha(public(job)) or len(saved["lines"]) != job["plies"] + 1:
            raise ValueError("Wrong November game")
        # Hash before looking at the played move or its rank. The last board has no label.
        side = int(not job["white"])
        eligible = list(range(1 if side else 2, job["plies"], 2))
        stats["reviewed_after_first"] += len(eligible)
        if not eligible:
            yield identity(job["site"]), []
            continue
        chosen = sorted(eligible, key=lambda p: key(f"next:{job['site']}:{p}"))[:12]
        selected = {p: saved["lines"][p] for p in chosen}
        if not all(selected.values()):
            raise ValueError("Missing search")
        rows = list(replay(parse(job["pgn"]), selected))
        stats["forced"] += len(chosen) - len(rows)
        yield identity(job["site"]), rows


def prepare():
    OUT.mkdir(exist_ok=True, parents=True)
    seen = set()
    records = {}
    for split in SPLITS:
        stats = Counter()
        groups = november(stats) if split == "november" else early(split, stats)
        path = OUT / f"{split}.jsonl"
        with path.open("w") as f:
            for game, rows in groups:
                if game in seen:
                    raise ValueError("Repeated game across samples")
                seen.add(game)
                stats["games"] += 1
                stats["represented"] += bool(rows)
                for row in rows:
                    stats["moves"] += 1
                    print(json.dumps(dict(game=game, **row), separators=(",", ":")), file=f)
        records[split] = dict(stats, sha256=digest(path))
        print(split, records[split], flush=True)
    (OUT / "inputs.json").write_text(json.dumps(records, indent=2) + "\n")


if __name__ == "__main__":
    prepare()
