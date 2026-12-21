"""Export only the fixed batch Maia-3 policy for the local WASM worker."""

from pathlib import Path

import chess
import onnx
import torch
from next_policy_models import maia3

DEST = Path("data/candidate/maia3.onnx")


class PortableNorm(torch.nn.Module):
    """Express PyTorch's last-axis RMSNorm in ONNX opset 17 operations."""

    def __init__(self, layer):
        super().__init__()
        if len(layer.normalized_shape) != 1 or layer.weight is None:
            raise ValueError("Unexpected normalization")
        self.weight = layer.weight
        self.eps = torch.finfo(torch.float32).eps if layer.eps is None else layer.eps

    def forward(self, x):
        return x * torch.rsqrt(x.square().mean(dim=-1, keepdim=True) + self.eps) * self.weight


class Policy(torch.nn.Module):
    def __init__(self, model):
        super().__init__()
        self.model = model

    def forward(self, boards, ratings):
        return self.model(boards, ratings[:1], ratings[1:])[0]


def export():
    torch.set_num_threads(1)
    torch.backends.mha.set_fastpath_enabled(False)
    model, encode, vocab, _ = maia3(False)
    tokens, _, _ = encode(dict(history=[chess.STARTING_FEN], stm=1500, opp=1800))
    if tokens.shape != (64, 97) or len(vocab) != 4352:
        raise ValueError("Unexpected Maia-3 specification")
    # Channel 97 is the time label, discarded by the upstream forward pass.
    args = tokens[None, :, :96].contiguous(), torch.tensor([1500.0, 1800.0])
    for name, layer in list(model.named_modules()):
        if isinstance(layer, torch.nn.RMSNorm):
            model.set_submodule(name, PortableNorm(layer))
    DEST.parent.mkdir(parents=True, exist_ok=True)
    tmp = DEST.with_suffix(".partial")
    torch.onnx.export(
        Policy(model).eval(),
        args,
        tmp,
        input_names=["boards", "ratings"],
        output_names=["logits"],
        opset_version=17,
        dynamo=False,
        external_data=False,
    )
    onnx.checker.check_model(str(tmp), full_check=True)
    tmp.replace(DEST)
    print(DEST, DEST.stat().st_size)


if __name__ == "__main__":
    export()
