"""Run the frozen neural policies locally. No played move goes to a predictor."""

import argparse
import json
import subprocess
from functools import lru_cache
from pathlib import Path
from time import perf_counter
from types import SimpleNamespace

import chess
import numpy as np
from next_policy_data import OUT, SPLITS, digest

USE = ("maia3", "board", "maia", "blitz", "rapid")
CHECKSUM = {
    "maia3-5m.pt": "ba14208b2992d85502f5fb501934abf6aaaeb355e9f3fdf90e326911f562524f",
    "blitz_model.pt": "5090d5d0d49dc29787c08d13febbed5b2da81a18c2ddcd8a90070cd3b43c44b2",
    "rapid_model.pt": "65aae8465eed5e65df66a24ea7370715579f9e5435098d06fe18bdb1e267e997",
}


def checkpoint(name):
    import torch

    path = OUT / name
    if digest(path) != CHECKSUM[name]:
        raise ValueError(f"Unexpected {name}")
    return torch.load(path, map_location="cpu", weights_only=True)


def maia3(board_only):
    from maia3.dataset import get_historical_tokens, tokenize_board
    from maia3.model_registry import resolve_model_spec
    from maia3.models import MAIA3Model
    from maia3.utils import get_all_possible_moves, mirror_move

    cfg = SimpleNamespace(**resolve_model_spec("5m").config)
    model = MAIA3Model(cfg)
    state = checkpoint("maia3-5m.pt")
    model.load_state_dict({k.replace("smolgen", "gab"): v for k, v in state.items()})

    @lru_cache(maxsize=512)
    def tokens(fen):
        return tokenize_board(chess.Board(fen))

    def encode(x):
        fens = x["history"][-1:] if board_only else x["history"]
        t = get_historical_tokens([tokens(fen) for fen in fens], cfg, 0, 0, 0, 0)
        return t, x["stm"], x["opp"]

    return model.eval(), encode, get_all_possible_moves(), mirror_move


def maia2(name):
    import maia2
    from maia2.main import MAIA2Model
    from maia2.utils import (
        board_to_tensor,
        create_elo_dict,
        get_all_possible_moves,
        map_to_category,
        mirror_move,
        parse_args,
    )

    cfg = parse_args(maia2.__path__[0] + "/configs/maia2-training.yaml")
    elos = create_elo_dict()
    moves = get_all_possible_moves()
    model = MAIA2Model(len(moves), elos, cfg)
    state = checkpoint(f"{name}_model.pt")["model_state_dict"]
    model.load_state_dict({k.removeprefix("module."): v for k, v in state.items()})

    def encode(x):
        b = chess.Board(x["history"][-1])
        t = board_to_tensor(b if b.turn else b.mirror())
        return t, map_to_category(x["stm"], elos), map_to_category(x["opp"], elos)

    return model.eval(), encode, moves, mirror_move


def neural(inputs, name):
    import torch

    model, encode, vocab, mirror = (
        maia3(name == "board") if name in ("maia3", "board") else maia2(name)
    )
    ids = {u: i for i, u in enumerate(vocab)}
    with torch.inference_mode():
        for i in range(0, len(inputs), 32):
            batch = inputs[i : i + 32]
            boards, self_elo, opp_elo = zip(*(encode(x) for x in batch), strict=True)
            logits, _, _ = model(torch.stack(boards), torch.tensor(self_elo), torch.tensor(opp_elo))
            for x, scores in zip(batch, logits, strict=True):
                white = x["history"][-1].split()[1] == "w"
                legal = [ids[u if white else mirror(u)] for u in x["moves"]]
                yield scores[legal].softmax(dim=0).numpy()


def original(inputs):
    cases = [dict(fen=x["history"][-1], elo=x["stm"]) for x in inputs]
    result = subprocess.run(
        ["node", str(Path(__file__).with_name("next_policy_maia.mjs"))],
        input=json.dumps(cases),
        stdout=subprocess.PIPE,
        text=True,
        check=True,
    )
    for x, policy in zip(inputs, json.loads(result.stdout), strict=True):
        if set(policy) != set(x["moves"]):
            raise ValueError("Incomplete Maia distribution")
        yield np.asarray([policy[u] for u in x["moves"]])


def read_rows(split):
    path = OUT / f"{split}.jsonl"
    stamp = json.loads((OUT / "inputs.json").read_bytes())[split]
    if digest(path) != stamp["sha256"]:
        raise ValueError("Input sample changed")
    with path.open() as f:
        return list(map(json.loads, f)), stamp["sha256"]


def run(split, names):
    rows, source = read_rows(split)
    inputs = [row["x"] for row in rows]
    for name in names:
        if split == "september" and name != "maia3":
            continue
        start = perf_counter()
        probs = original(inputs) if name == "maia" else neural(inputs, name)
        p = np.concatenate(list(probs))
        print(split, name, len(inputs), len(p), round(perf_counter() - start, 2), flush=True)
        np.savez(OUT / f"{split}-{name}.npz", p=p, source=source, name=name)


if __name__ == "__main__":
    import torch

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--models", nargs="+", choices=USE, default=USE)
    parser.add_argument("--splits", nargs="+", choices=SPLITS, default=SPLITS)
    args = parser.parse_args()
    torch.set_num_threads(2)
    torch.set_num_interop_threads(1)
    for split in args.splits:
        run(split, args.models)
