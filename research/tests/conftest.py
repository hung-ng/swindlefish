"""Put `research/` on sys.path so `scripts.*` imports resolve.

Two test modules import the scripts as a package (`from scripts.foo import ...`)
rather than inserting `scripts/` onto sys.path the way their siblings do. That
used to work only as a side effect of the editable install placing the repo root
on sys.path; pinning it here makes it independent of the install layout.
"""

from __future__ import annotations

import sys
from pathlib import Path

_ROOT = Path(__file__).resolve().parents[1]
if str(_ROOT) not in sys.path:
    sys.path.insert(0, str(_ROOT))
