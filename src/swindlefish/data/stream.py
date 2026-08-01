"""Streaming reader for Lichess `.zst` monthly dumps.

A monthly dump is ~33 GB compressed and ~250 GB decompressed, so neither form is
assumed to fit on disk. Everything here is incremental: zstd frames are decoded a
chunk at a time and games are yielded as soon as their text is complete, so peak
memory is one chunk plus one game regardless of how large the archive is.

The source may be a local path or an HTTP URL. The URL form matters because it
removes the need to store the archive at all — Phase 2 of plan 001 only needs the
first few hundred thousand qualifying positions, which live in the first few GB of
a stream that never touches the filesystem.
"""

from __future__ import annotations

import http.client
import io
import sys
import time
import urllib.request
from collections.abc import Iterator
from contextlib import contextmanager
from typing import IO, BinaryIO

import zstandard as zstd

# Bytes pulled from the decompressor per read. 8 MiB is large enough that per-call
# overhead disappears against the decode cost, small enough to stay cache-friendly.
CHUNK_SIZE = 8 * 1024 * 1024

# Lichess dumps are written with a very large window; the decompressor has to be
# told to allow it or it refuses the frame.
MAX_WINDOW_SIZE = 2**31

_USER_AGENT = "swindlefish/0.0.1 (research; +https://github.com/hung-ng/swindlefish)"


class ResumingHTTPReader(io.RawIOBase):
    """A forward-only binary stream over HTTP that reconnects after a dropped read.

    Multi-gigabyte reads over a single connection do not reliably survive to the
    end — a `BrokenPipeError`, `IncompleteRead` or timeout part-way through is
    normal, not exceptional, and on a long extraction it costs the entire run.

    zstd needs an unbroken byte sequence, so the reconnection has to be invisible
    *below* the decompressor rather than handled by the caller. This class tracks
    the absolute byte offset it has delivered and, on failure, reopens with a
    `Range: bytes=<offset>-` header and carries on from exactly where it stopped.
    The decompressor never learns that anything happened.

    Requires the server to support range requests; `database.lichess.org` does.
    Without that support the retry cannot be positioned and the error propagates.
    """

    def __init__(self, url: str, max_retries: int = 8, backoff: float = 2.0) -> None:
        self._url = url
        self._max_retries = max_retries
        self._backoff = backoff
        self._offset = 0
        self._response: BinaryIO | None = None
        self._retries = 0
        self._connect()

    def _connect(self) -> None:
        headers = {"User-Agent": _USER_AGENT, "Accept-Encoding": "identity"}
        if self._offset:
            headers["Range"] = f"bytes={self._offset}-"
        request = urllib.request.Request(self._url, headers=headers)
        self._response = urllib.request.urlopen(request)  # noqa: S310 - scheme checked by caller

    def readable(self) -> bool:
        return True

    def readinto(self, buffer) -> int:  # type: ignore[override]
        while True:
            try:
                assert self._response is not None
                n = self._response.readinto(buffer)
                if n:
                    self._offset += n
                    # A successful read means the stream is healthy again; reset
                    # the budget so a long run is not killed by scattered faults.
                    self._retries = 0
                return n
            except (OSError, http.client.HTTPException) as exc:
                self._retries += 1
                if self._retries > self._max_retries:
                    raise
                delay = self._backoff * self._retries
                print(
                    f"  stream error at byte {self._offset:,} ({type(exc).__name__}); "
                    f"resuming in {delay:.0f}s "
                    f"[retry {self._retries}/{self._max_retries}]",
                    file=sys.stderr,
                )
                time.sleep(delay)
                try:
                    if self._response is not None:
                        self._response.close()
                except Exception:  # noqa: BLE001 - the old socket is already broken
                    pass
                self._connect()

    def close(self) -> None:
        try:
            if self._response is not None:
                self._response.close()
        finally:
            super().close()


@contextmanager
def _open_source(source: str) -> Iterator[BinaryIO]:
    """Yield a readable binary stream for a local path or an HTTP(S) URL."""
    if source.startswith(("http://", "https://")):
        # Buffered so the decompressor's reads do not each become a socket call.
        reader = io.BufferedReader(ResumingHTTPReader(source), buffer_size=1 << 20)
        try:
            yield reader
        finally:
            reader.close()
    else:
        with open(source, "rb") as handle:
            yield handle


def iter_raw_blocks(source: str) -> Iterator[str]:
    """Yield decompressed text from `source` in chunks.

    Split out from `iter_games` so tests can exercise game-splitting on plain text
    without needing a compressed fixture.
    """
    with _open_source(source) as raw:
        decompressor = zstd.ZstdDecompressor(max_window_size=MAX_WINDOW_SIZE)
        with decompressor.stream_reader(raw) as reader:
            while True:
                chunk = reader.read(CHUNK_SIZE)
                if not chunk:
                    return
                # errors="replace" rather than strict: a single malformed byte
                # somewhere in 33 GB should not abort a multi-hour ingestion.
                yield chunk.decode("utf-8", errors="replace")


def split_games(chunks: Iterator[str]) -> Iterator[str]:
    """Reassemble a stream of arbitrary text chunks into whole PGN games.

    Games are separated by a blank line followed by the next `[Event ` tag. Chunk
    boundaries fall anywhere, including mid-move, so a carry buffer holds the
    partial tail until the next chunk completes it.
    """
    separator = "\n\n[Event "
    buffer = ""
    for chunk in chunks:
        buffer += chunk
        # Keep the final fragment: it may be a partial game awaiting more input.
        parts = buffer.split(separator)
        buffer = parts.pop()
        for part in parts:
            # Only the very first game of the whole stream carries its own
            # `[Event ` prefix; the separator consumed it for every other game.
            yield part if part.startswith("[Event ") else "[Event " + part
    tail = buffer.strip()
    if tail:
        yield tail if tail.startswith("[Event ") else "[Event " + tail


def iter_games(source: str, limit: int | None = None) -> Iterator[str]:
    """Yield whole PGN game texts from a `.zst` dump at `source`.

    `limit` stops after that many games, which is what makes an HTTP source cheap:
    the connection is closed once enough games have been seen and the remaining
    tens of gigabytes are never transferred.
    """
    for count, game in enumerate(split_games(iter_raw_blocks(source)), start=1):
        yield game
        if limit is not None and count >= limit:
            return


def open_text_stream(handle: IO[bytes]) -> Iterator[str]:
    """Adapt an already-open binary handle into the chunk stream `split_games` wants.

    Used by tests and by callers that have their own transport.
    """
    decompressor = zstd.ZstdDecompressor(max_window_size=MAX_WINDOW_SIZE)
    with decompressor.stream_reader(handle) as reader:
        while True:
            chunk = reader.read(CHUNK_SIZE)
            if not chunk:
                return
            yield chunk.decode("utf-8", errors="replace")
