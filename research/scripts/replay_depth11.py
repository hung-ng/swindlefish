"""Replay the native study in the app with Maia, including live worker checks."""

import argparse
import json

from replay_v62 import public, serve
from search_depth11 import ROOT, roster, sha

EVALUATORS = {"classical": "classical", "nnue": "nnue", "fast": "nnue11"}
IDENTITY = {
    "classical": "sf16-classical/d12/schema3",
    "nnue": "sf16-nnue-5af11540bbfe/d12/schema3",
    "fast": "sf16-nnue-5af11540bbfe/d11/schema3",
}
VERIFY_GAMES = 8


class Recorded:
    def __init__(self, mode, games, study):
        self.mode = mode
        self.digest = sha(study)
        self.games = {j["id"]: public(j) for j in games}

    def __call__(self, ident):
        file = ROOT / "games" / (ident + ".json")
        if not file.exists():
            return None
        data = json.loads(file.read_text())
        if data["study"] != self.digest or data["game"] != self.games[ident]:
            raise ValueError("Different study or roster")
        # Send only the candidate lists for this evaluator. Keep judge labels out of the app.
        return json.dumps(
            dict(
                engine=IDENTITY[self.mode],
                candidates=[r["moves"] for r in data["modes"][self.mode]],
            )
        ).encode()


def run(mode):
    games, manifest = roster()
    serve(
        EVALUATORS[mode],
        32,
        16,
        4,
        1,
        mode + "-replay",
        7200,
        "maia",
        root=ROOT,
        recorded=Recorded(mode, games, manifest),
        verify_count=VERIFY_GAMES,
    )


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("mode", choices=EVALUATORS)
    run(**vars(p.parse_args()))
