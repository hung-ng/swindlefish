"""Tests for the streaming `.zst` reader.

The chunk-boundary tests matter most: real chunks split games at arbitrary byte
offsets, and an off-by-one in the carry buffer would drop or merge games in a way
that only shows up as a slightly wrong dataset, never as an error.
"""

from __future__ import annotations

import io

import pytest
import zstandard as zstd

from swindlefish.data.stream import iter_games, open_text_stream, split_games

GAME_A = '[Event "A"]\n[Result "1-0"]\n\n1. e4 1-0'
GAME_B = '[Event "B"]\n[Result "0-1"]\n\n1. d4 0-1'
GAME_C = '[Event "C"]\n[Result "1/2-1/2"]\n\n1. c4 1/2-1/2'

STREAM_TEXT = "\n\n".join([GAME_A, GAME_B, GAME_C])


def test_split_games_single_chunk():
    games = list(split_games(iter([STREAM_TEXT])))
    assert games == [GAME_A, GAME_B, GAME_C]


def test_split_games_across_chunk_boundaries():
    # Split the stream into many small chunks so boundaries land mid-tag, mid-move
    # and mid-separator.
    for size in (1, 3, 7, 13, 64):
        chunks = [STREAM_TEXT[i : i + size] for i in range(0, len(STREAM_TEXT), size)]
        games = list(split_games(iter(chunks)))
        assert games == [GAME_A, GAME_B, GAME_C], f"failed at chunk size {size}"


def test_split_games_handles_empty_stream():
    assert list(split_games(iter([]))) == []


def test_split_games_preserves_event_prefix():
    games = list(split_games(iter([STREAM_TEXT])))
    assert all(g.startswith("[Event ") for g in games)


def test_open_text_stream_round_trip():
    compressed = zstd.ZstdCompressor().compress(STREAM_TEXT.encode())
    games = list(split_games(open_text_stream(io.BytesIO(compressed))))
    assert games == [GAME_A, GAME_B, GAME_C]


class TestResumingHTTPReader:
    """Reconnection has to be invisible to zstd, so it is tested at the byte level."""

    def _reader(self, payload: bytes, fail_after: int, monkeypatch):
        """A reader over `payload` whose connection drops once, mid-stream."""
        from swindlefish.data import stream

        state = {"failed": False}

        class FakeResponse:
            def __init__(self, offset: int) -> None:
                self.buf = io.BytesIO(payload[offset:])
                self.offset = offset

            def readinto(self, b):
                # Fail exactly once, after `fail_after` absolute bytes.
                if not state["failed"] and self.offset + self.buf.tell() >= fail_after:
                    state["failed"] = True
                    raise BrokenPipeError(32, "Broken pipe")
                return self.buf.readinto(b)

            def close(self):
                pass

        def fake_urlopen(request, *a, **kw):
            rng = request.headers.get("Range", "")
            offset = int(rng.removeprefix("bytes=").rstrip("-")) if rng else 0
            return FakeResponse(offset)

        monkeypatch.setattr(stream.urllib.request, "urlopen", fake_urlopen)
        monkeypatch.setattr(stream.time, "sleep", lambda _s: None)
        return stream.ResumingHTTPReader("https://example.test/x.zst")

    def test_resumes_after_broken_pipe(self, monkeypatch):
        payload = bytes(range(256)) * 400  # 102,400 bytes
        reader = self._reader(payload, fail_after=50_000, monkeypatch=monkeypatch)
        got = io.BufferedReader(reader, buffer_size=4096).read()
        # The whole payload arrives intact despite the mid-stream failure: no bytes
        # lost at the seam, none duplicated.
        assert got == payload

    def test_resume_preserves_zstd_stream(self, monkeypatch):
        raw = STREAM_TEXT.encode() * 200
        payload = zstd.ZstdCompressor().compress(raw)
        reader = self._reader(payload, fail_after=len(payload) // 2, monkeypatch=monkeypatch)
        buffered = io.BufferedReader(reader, buffer_size=4096)
        assert zstd.ZstdDecompressor().stream_reader(buffered).read() == raw

    def test_gives_up_after_max_retries(self, monkeypatch):
        from swindlefish.data import stream

        def always_fail(request, *a, **kw):
            class Dead:
                def readinto(self, b):
                    raise BrokenPipeError(32, "Broken pipe")

                def close(self):
                    pass

            return Dead()

        monkeypatch.setattr(stream.urllib.request, "urlopen", always_fail)
        monkeypatch.setattr(stream.time, "sleep", lambda _s: None)
        reader = stream.ResumingHTTPReader("https://example.test/x.zst", max_retries=2)
        with pytest.raises(BrokenPipeError):
            reader.readinto(bytearray(16))


def test_iter_games_respects_limit(tmp_path):
    archive = tmp_path / "games.pgn.zst"
    archive.write_bytes(zstd.ZstdCompressor().compress(STREAM_TEXT.encode()))

    assert list(iter_games(str(archive), limit=2)) == [GAME_A, GAME_B]
    assert len(list(iter_games(str(archive)))) == 3
