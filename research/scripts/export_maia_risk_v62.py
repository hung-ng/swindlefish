"""Export the separate Maia mistake classifiers for both candidate evaluators."""

import json
from pathlib import Path

from fit_policy_v61 import v6_bundle


def export(mode):
    models, scale = v6_bundle(mode)
    target = Path("app/src/model") / ("maiaRiskNNUE.json" if mode == "nnue" else "maiaRisk.json")
    target.write_text(
        json.dumps(
            dict(tree=models["maia"], scale=scale["maia"]), separators=(",", ":"), allow_nan=False
        )
        + "\n"
    )


if __name__ == "__main__":
    for mode in ("classical", "nnue"):
        export(mode)
