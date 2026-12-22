"""Download and verify small standard chess tablebases. No game data leaves this machine."""

import hashlib
import re
import subprocess
from pathlib import Path

BASE = "https://tablebase.lichess.ovh/tables/standard/"
ROOT = Path("data/next/endgame/tb")
# Pin the two published checksum lists. Refuse new filenames or changed contents.
LISTS = (
    (
        "sha256",
        "6dc75697fd9af1e171f45b48ceed5910a913054bf9f48b8c83163232d784a783",
        r"[KQRBNP]+v[KQRBNP]+\.rtbw",
        "3-4-5-wdl/",
        "sha256",
        145,
    ),
    (
        "Gaviota/Gaviota.cp4.sha1",
        "957b1be23d6a414499e0141b2667e18f23be70dd851765e24c6f0ad4dc199a4d",
        r"[kqrbnp]{3,4}\.gtb\.cp4",
        "Gaviota/",
        "sha1",
        35,
    ),
)


def fetch(path, url, algorithm, digest):
    def matches(file):
        with file.open("rb") as data:
            return hashlib.file_digest(data, algorithm).hexdigest() == digest

    if path.exists() and matches(path):
        return
    tmp = path.with_suffix(".partial")
    subprocess.run(
        ["curl", "-fsS", "--max-time", "120", "--retry", "2", BASE + url, "-o", tmp],
        check=True,
    )
    if not matches(tmp):
        raise ValueError(f"Checksum failed for {url}")
    tmp.replace(path)


def download():
    ROOT.mkdir(exist_ok=True, parents=True)
    for url, checksum, pattern, directory, hash_name, count in LISTS:
        index = ROOT / Path(url).name
        fetch(index, url, "sha256", checksum)
        files = [
            (name, digest)
            for line in index.read_text().splitlines()
            for digest, name in [line.split()]
            if re.fullmatch(pattern, name) and len(name.split(".")[0]) <= 6
        ]
        if len(files) != count:
            raise ValueError(f"Expected {count} files in {url}, got {len(files)}")
        for i, (name, digest) in enumerate(files, 1):
            fetch(ROOT / name, directory + name, hash_name, digest)
            if i % 10 == 0 or i == count:
                print(directory, i, "/", count, flush=True)


if __name__ == "__main__":
    download()
