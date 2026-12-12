"""Read evenly spaced windows of a Lichess dump with HTTP range requests.

Plan 001 step 3. A month's stream is in time order, so reading its first 83,000
eligible games samples only the first hours of the 1st. The dumps have pzstd layout:
independent zstd frames of about 4.65 MB, each preceded by a 12-byte skippable frame
that gives the next frame's compressed length. Any frame can be decoded on its own,
so a window can start anywhere in the file.

The design is fixed by the plan: 32 windows per month, window k starting at byte
`(k + 0.5) * size / 32`. Each window is one range request sized for 3 frames. It
skips to the first frame header, decodes 2 frames, and drops the partial games at
both ends of the decoded text.
"""

from __future__ import annotations

import http.client
import io
import struct
import sys
import time
import urllib.request
from collections import deque
from collections.abc import Callable, Iterator
from concurrent.futures import Future, ThreadPoolExecutor
from dataclasses import dataclass, field
from pathlib import Path

import zstandard as zstd

from swindlefish.data.stream import _USER_AGENT, MAX_WINDOW_SIZE

SKIPPABLE_MAGIC = 0x184D2A50
ZSTD_MAGIC = 0xFD2FB528
HEADER_BYTES = 12
_HEADER = struct.Struct("<III")
_MAGIC_BYTES = struct.pack("<I", SKIPPABLE_MAGIC)
_ZSTD_MAGIC_BYTES = struct.pack("<I", ZSTD_MAGIC)

# Plan 001's fixed window design.
WINDOWS_PER_MONTH = 32
FRAMES_PER_WINDOW = 2
FRAMES_PER_REQUEST = 3
# Frames measured on the 2025-11 dump were 4,648,452 to 4,657,764 bytes. 5,000,000
# leaves room for larger frames, so a 3-frame request nearly always holds the 2
# frames after the first header.
FRAME_BYTES_ESTIMATE = 5_000_000
DEFAULT_FETCH_BYTES = FRAMES_PER_REQUEST * FRAME_BYTES_ESTIMATE

# The Lichess server limits each connection to a few MB/s. The plan caps parallel
# connections at 4.
MAX_WORKERS = 4

_SEPARATOR = "\n\n[Event "

Fetch = Callable[[int, int], bytes]


def window_offsets(size: int, n_windows: int = WINDOWS_PER_MONTH, phase: float = 0.5) -> list[int]:
    """Byte offset of each window: `(k + phase) * size / n` for k = 0..n-1.

    The plan's fitting corpus uses phase 0.5. Plan 001 v3.1 reads fresh games at phase
    0.25: a quarter of the spacing away, so no window overlaps a phase-0.5 window.
    """
    if not 0.0 <= phase < 1.0:
        raise ValueError(f"phase must be in [0, 1), got {phase}")
    return [int((k + phase) * size / n_windows) for k in range(n_windows)]


def window_caps(total: int, n_windows: int) -> list[int]:
    """Split `total` games across windows, as evenly as integers allow.

    The first `total % n` windows take one extra game.
    """
    base, extra = divmod(total, n_windows)
    return [base + 1 if k < extra else base for k in range(n_windows)]


def find_frame_header(buf: bytes, start: int = 0) -> int | None:
    """Offset of the first pzstd frame header at or after `start`, or None.

    A header counts only when its whole structure is present: the skippable magic, a
    length field of 4, a compressed length, and the zstd magic right after. The magic
    alone can occur by chance inside compressed data.
    """
    position = start
    while True:
        i = buf.find(_MAGIC_BYTES, position)
        if i < 0 or i + HEADER_BYTES + 4 > len(buf):
            return None
        _, length_field, _ = _HEADER.unpack_from(buf, i)
        if length_field == 4 and buf[i + HEADER_BYTES : i + HEADER_BYTES + 4] == _ZSTD_MAGIC_BYTES:
            return i
        position = i + 1


def split_frames(buf: bytes, header: int, max_frames: int) -> list[bytes]:
    """Up to `max_frames` complete zstd frames, starting at the header at `header`.

    Frames follow one another directly, each behind its own header. Stops at the
    first frame the buffer does not hold in full.
    """
    frames: list[bytes] = []
    position = header
    while len(frames) < max_frames and position + HEADER_BYTES <= len(buf):
        magic, length_field, compressed = _HEADER.unpack_from(buf, position)
        if magic != SKIPPABLE_MAGIC or length_field != 4:
            raise ValueError(f"expected a pzstd frame header at byte {position}")
        start = position + HEADER_BYTES
        end = start + compressed
        if end > len(buf):
            break
        frames.append(bytes(buf[start:end]))
        position = end
    return frames


def decode_frames(frames: list[bytes]) -> str:
    """Decompress consecutive frames and join them as text.

    The bytes are joined before decoding, since a frame cut can split a UTF-8
    character.
    """
    decompressor = zstd.ZstdDecompressor(max_window_size=MAX_WINDOW_SIZE)
    parts = []
    for frame in frames:
        with decompressor.stream_reader(io.BytesIO(frame)) as reader:
            parts.append(reader.read())
    return b"".join(parts).decode("utf-8", errors="replace")


def complete_games(text: str) -> list[str]:
    """Whole games in a piece of PGN cut at arbitrary points.

    Splits on the blank line before each `[Event ` tag and drops the first and last
    pieces. The first piece goes even when the text starts with `[Event `, because a
    cut can land there by chance and the bytes before it are not available to show
    the game started there.
    """
    pieces = text.split(_SEPARATOR)
    return ["[Event " + piece for piece in pieces[1:-1]]


@dataclass
class Window:
    """One decoded window and what it took to read it."""

    index: int
    offset: int
    header_offset: int | None
    frames: int
    games: list[str] = field(repr=False)
    bytes_fetched: int
    seconds: float

    @property
    def short(self) -> bool:
        """Fewer frames decoded than the window asked for."""
        return self.frames < FRAMES_PER_WINDOW


def read_window(
    fetch: Fetch,
    offset: int,
    *,
    index: int = 0,
    frames: int = FRAMES_PER_WINDOW,
    fetch_bytes: int = DEFAULT_FETCH_BYTES,
) -> Window:
    """Fetch `fetch_bytes` from `offset` in one request and decode `frames` frames."""
    started = time.monotonic()
    buf = fetch(offset, fetch_bytes)
    relative = find_frame_header(buf, 0)
    if relative is None:
        return Window(index, offset, None, 0, [], len(buf), time.monotonic() - started)
    chosen = split_frames(buf, relative, frames)
    games = complete_games(decode_frames(chosen)) if chosen else []
    return Window(
        index,
        offset,
        offset + relative,
        len(chosen),
        games,
        len(buf),
        time.monotonic() - started,
    )


def iter_windows(
    fetch: Fetch,
    size: int,
    *,
    n_windows: int = WINDOWS_PER_MONTH,
    frames: int = FRAMES_PER_WINDOW,
    fetch_bytes: int = DEFAULT_FETCH_BYTES,
    workers: int = MAX_WORKERS,
    phase: float = 0.5,
) -> Iterator[Window]:
    """Yield every window in index order, reading up to `workers` at once.

    At most `workers` windows are in flight or waiting to be consumed, so memory
    holds a bounded number of decoded windows however slowly the caller parses.
    """
    if not 1 <= workers <= MAX_WORKERS:
        raise ValueError(f"workers must be between 1 and {MAX_WORKERS}")
    offsets = window_offsets(size, n_windows, phase)
    with ThreadPoolExecutor(max_workers=workers) as pool:
        pending: deque[Future[Window]] = deque()
        submitted = 0
        try:
            while submitted < len(offsets) or pending:
                while submitted < len(offsets) and len(pending) < workers:
                    pending.append(
                        pool.submit(
                            read_window,
                            fetch,
                            offsets[submitted],
                            index=submitted,
                            frames=frames,
                            fetch_bytes=fetch_bytes,
                        )
                    )
                    submitted += 1
                yield pending.popleft().result()
        finally:
            for future in pending:
                future.cancel()


# --- Sources -------------------------------------------------------------------------


def http_fetcher(url: str, *, max_retries: int = 6, backoff: float = 2.0) -> Fetch:
    """A `Fetch` over HTTP range requests, retrying dropped or short reads."""

    def fetch(start: int, length: int) -> bytes:
        attempt = 0
        while True:
            try:
                request = urllib.request.Request(
                    url,
                    headers={
                        "User-Agent": _USER_AGENT,
                        "Accept-Encoding": "identity",
                        "Range": f"bytes={start}-{start + length - 1}",
                    },
                )
                with urllib.request.urlopen(request, timeout=60) as response:  # noqa: S310
                    if response.status != 206:
                        raise OSError(f"expected 206 Partial Content, got {response.status}")
                    content_range = response.headers.get("Content-Range", "")
                    if not content_range.startswith(f"bytes {start}-"):
                        raise OSError(f"unexpected Content-Range {content_range!r}")
                    data = response.read()
                expected = int(content_range.split("-")[1].split("/")[0]) - start + 1
                if len(data) != expected:
                    raise http.client.IncompleteRead(data, expected - len(data))
                return data
            except (OSError, http.client.HTTPException) as exc:
                attempt += 1
                if attempt > max_retries:
                    raise
                delay = backoff * attempt
                print(
                    f"  range {start:,}+{length:,} failed ({type(exc).__name__}: {exc}); "
                    f"retry {attempt}/{max_retries} in {delay:.0f}s",
                    file=sys.stderr,
                )
                time.sleep(delay)

    return fetch


def remote_size(url: str) -> int:
    """Content length from a HEAD request. Raises on a missing file."""
    request = urllib.request.Request(
        url, method="HEAD", headers={"User-Agent": _USER_AGENT, "Accept-Encoding": "identity"}
    )
    with urllib.request.urlopen(request, timeout=60) as response:  # noqa: S310
        return int(response.headers["Content-Length"])


def file_fetcher(path: str | Path) -> Fetch:
    """A `Fetch` over a local file, for tests and local copies."""

    def fetch(start: int, length: int) -> bytes:
        with open(path, "rb") as handle:
            handle.seek(start)
            return handle.read(length)

    return fetch


def open_windows(source: str, **options) -> Iterator[Window]:
    """`iter_windows` over a URL or a local path."""
    if source.startswith(("http://", "https://")):
        return iter_windows(http_fetcher(source), remote_size(source), **options)
    return iter_windows(file_fetcher(source), Path(source).stat().st_size, **options)
