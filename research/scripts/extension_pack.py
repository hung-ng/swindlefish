"""Store Maia-3 parameters at lower precision while retaining the browser input contract."""

from pathlib import Path

import numpy as np

SOURCE = Path("data/candidate/maia3.onnx")
ROOT = Path("data/extension")
VARIANTS = ("half", "weight8", "dynamic8")


def encode(weights, axis):
    maxima = np.max(np.abs(weights), axis=1 - axis)
    scale = np.where(maxima > 0, maxima / 127, 1.0).astype(np.float32)
    ints = np.rint(weights / np.expand_dims(scale, 1 - axis)).clip(-127, 127).astype(np.int8)
    return ints, scale


def store(graph, half):
    from onnx import TensorProto, helper, numpy_helper

    # Convert large remaining matrices only. Attention uses one shared 4096 x 64 matrix.
    axis = {
        n.input[1]: (1 if n.op_type == "MatMul" else 0)
        for n in graph.node
        if n.op_type in ("MatMul", "Gemm", "Einsum")
    }
    prefix, data = [], []
    for t in graph.initializer:
        if (
            t.name not in axis
            or t.data_type != TensorProto.FLOAT
            or len(t.dims) != 2
            or np.prod(t.dims) < 4096
        ):
            data.append(t)
            continue
        name = t.name
        w = numpy_helper.to_array(t)
        if half:
            data.append(numpy_helper.from_array(w.astype(np.float16), name + ".half"))
            prefix.append(helper.make_node("Cast", [name + ".half"], [name], to=TensorProto.FLOAT))
        else:
            ints, scale = encode(w, axis[name])
            keys = [name + s for s in (".w8", ".scale", ".zero")]
            data.extend(
                numpy_helper.from_array(a, k)
                for a, k in zip(
                    (ints, scale, np.zeros_like(scale, dtype=np.int8)), keys, strict=True
                )
            )
            prefix.append(helper.make_node("DequantizeLinear", keys, [name], axis=axis[name]))
    del graph.initializer[:]
    graph.initializer.extend(data)
    nodes = prefix + list(graph.node)
    del graph.node[:]
    graph.node.extend(nodes)


def pack(name):
    import onnx
    from onnxruntime.quantization import QuantType, quantize_dynamic

    if name not in VARIANTS:
        raise ValueError("Unknown policy export")
    path = ROOT / (name + ".onnx")
    if name == "dynamic8":
        quantize_dynamic(
            SOURCE,
            path,
            op_types_to_quantize=["MatMul", "Gemm"],
            per_channel=True,
            weight_type=QuantType.QInt8,
            extra_options={"MatMulConstBOnly": True},
        )
        model = onnx.load(path)
        if not any(n.op_type == "MatMulInteger" for n in model.graph.node):
            raise ValueError("Integer operators missing")
    else:
        model = onnx.load(SOURCE)
    store(model.graph, name == "half")
    onnx.checker.check_model(model, full_check=True)
    onnx.save(model, path)
    print(name, path.stat().st_size, flush=True)


if __name__ == "__main__":
    ROOT.mkdir(exist_ok=True, parents=True)
    for variant in VARIANTS:
        pack(variant)
