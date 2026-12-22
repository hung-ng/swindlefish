"""Row building: inputs that share a file name must not overwrite each other."""

from __future__ import annotations

from build_history_rows import out_names


def test_shared_names_are_prefixed_with_their_folder() -> None:
    names = out_names(
        ["d/train_a/shard0.parquet", "d/train_b/shard0.parquet", "d/x/2026-01.parquet"]
    )
    assert names == {
        "d/train_a/shard0.parquet": "train_a_shard0.parquet",
        "d/train_b/shard0.parquet": "train_b_shard0.parquet",
        "d/x/2026-01.parquet": "2026-01.parquet",
    }
    assert len(set(names.values())) == 3
