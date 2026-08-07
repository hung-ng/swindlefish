"""Download the Maia networks into `engines/weights/`.

Weights are ~1.2 MB each, 11 MB for the full set, and are not committed. This
exists so a fresh clone has one command to run rather than a README paragraph to
follow.

Usage:
    uv run python research/scripts/fetch_maia.py
"""

from __future__ import annotations

import argparse
import sys
import urllib.request
from pathlib import Path

from swindlefish.engines.maia import DEFAULT_WEIGHTS_DIR, MAIA_RATINGS

BASE_URL = "https://github.com/CSSLab/maia-chess/raw/master/maia_weights"

# A truncated download leaves a file that looks present but fails to load, which is
# a confusing failure a long way from its cause. Anything smaller than this is
# treated as junk and refetched.
MIN_PLAUSIBLE_BYTES = 100_000


def fetch(rating: int, destination: Path, force: bool = False) -> bool:
    """Download one network. Returns True if it was fetched, False if already present."""
    path = destination / f"maia-{rating}.pb.gz"
    if path.exists() and path.stat().st_size >= MIN_PLAUSIBLE_BYTES and not force:
        return False

    url = f"{BASE_URL}/maia-{rating}.pb.gz"
    request = urllib.request.Request(url, headers={"User-Agent": "swindlefish/0.0.1"})
    with urllib.request.urlopen(request) as response:  # noqa: S310 - fixed https URL
        payload = response.read()

    if len(payload) < MIN_PLAUSIBLE_BYTES:
        raise RuntimeError(f"{url} returned only {len(payload)} bytes; refusing to write")

    destination.mkdir(parents=True, exist_ok=True)
    path.write_bytes(payload)
    return True


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--dir", default=str(DEFAULT_WEIGHTS_DIR))
    parser.add_argument("--force", action="store_true", help="refetch even if present")
    args = parser.parse_args()

    destination = Path(args.dir)
    fetched = 0
    for rating in MAIA_RATINGS:
        if fetch(rating, destination, force=args.force):
            fetched += 1
            print(f"  fetched maia-{rating}", file=sys.stderr)
        else:
            print(f"  maia-{rating} already present", file=sys.stderr)

    print(f"\n{len(MAIA_RATINGS)} networks in {destination} ({fetched} newly fetched)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
