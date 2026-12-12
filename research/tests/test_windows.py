"""Tests for the windowed pzstd reader (Plan 001 step 3).

Lichess dumps have pzstd layout: independent zstd frames, each preceded by a 12-byte
skippable frame that gives the next frame's compressed length. The synthetic archives
here are built the same way, with frame boundaries cut at fixed byte counts so they
fall mid-game, mid-header and mid-move.
"""

from __future__ import annotations

import struct
import threading
import time

import pytest
import zstandard as zstd

from swindlefish.data.windows import (
    SKIPPABLE_MAGIC,
    ZSTD_MAGIC,
    complete_games,
    find_frame_header,
    iter_windows,
    read_window,
    split_frames,
    window_caps,
    window_offsets,
)


def _game(i: int) -> str:
    # Variable lengths so frame cuts land at different places within games.
    moves = " ".join(f"{n}. e4 {{ [%clk 0:03:00] }} {n}... e5" for n in range(1, 2 + i % 7))
    return f'[Event "Rated Blitz game"]\n[Site "https://lichess.org/g{i:04d}"]\n\n{moves} 1-0'


def _pzstd(text: bytes, chunk: int) -> tuple[bytes, list[int], list[int]]:
    """Archive `text` in pzstd layout. Returns the bytes, each frame header's byte
    offset in the archive, and each frame's starting offset in `text`."""
    compressor = zstd.ZstdCompressor(write_content_size=False, write_checksum=True)
    out = bytearray()
    headers, text_starts = [], []
    for start in range(0, len(text), chunk):
        frame = compressor.compress(text[start : start + chunk])
        headers.append(len(out))
        text_starts.append(start)
        out += struct.pack("<III", SKIPPABLE_MAGIC, 4, len(frame)) + frame
    return bytes(out), headers, text_starts


GAMES = [_game(i) for i in range(400)]
TEXT = "\n\n".join(GAMES).encode()
GAME_STARTS = []
_pos = 0
for _g in GAMES:
    GAME_STARTS.append(_pos)
    _pos += len(_g.encode()) + 2
CHUNK = 997  # prime, so cuts drift through the games
ARCHIVE, HEADERS, TEXT_STARTS = _pzstd(TEXT, CHUNK)


def _fetcher(data: bytes):
    def fetch(start: int, length: int) -> bytes:
        return data[start : start + length]

    return fetch


def _expected_games(text_from: int, text_to: int) -> list[str]:
    """Games a window over text[text_from:text_to] must return: every game that
    starts strictly after the window's first byte and whose following separator
    ends inside the window. The first and last pieces are always dropped."""
    out = []
    for i, start in enumerate(GAME_STARTS[:-1]):
        separator_end = GAME_STARTS[i + 1] + len("[Event ")
        if start > text_from and separator_end <= text_to:
            out.append(GAMES[i])
    return out


class TestOffsetsAndCaps:
    def test_window_offsets_are_mid_slot(self):
        assert window_offsets(3200, 32) == [50 + 100 * k for k in range(32)]
        assert window_offsets(29_372_189_630, 32)[0] == int(0.5 * 29_372_189_630 / 32)

    def test_window_phase_moves_every_offset(self):
        assert window_offsets(3200, 32, phase=0.25) == [25 + 100 * k for k in range(32)]
        assert window_offsets(3200, 32) == window_offsets(3200, 32, phase=0.5)

    def test_window_phase_outside_the_slot_is_refused(self):
        with pytest.raises(ValueError, match="phase"):
            window_offsets(3200, 32, phase=1.0)

    def test_caps_spread_the_total_evenly(self):
        caps = window_caps(83_000, 32)
        assert sum(caps) == 83_000
        assert max(caps) - min(caps) <= 1
        assert caps == sorted(caps, reverse=True)
        assert window_caps(6, 4) == [2, 2, 1, 1]


class TestFrameHeaders:
    def test_finds_the_next_header_at_or_after_start(self):
        assert find_frame_header(ARCHIVE, 0) == HEADERS[0]
        assert find_frame_header(ARCHIVE, HEADERS[2] + 1) == HEADERS[3]
        assert find_frame_header(ARCHIVE, HEADERS[5]) == HEADERS[5]

    def test_ignores_a_magic_number_without_frame_structure(self):
        # The skippable magic with the wrong length field, then with no zstd frame after.
        fake = struct.pack("<II", SKIPPABLE_MAGIC, 9) + b"\x00" * 8
        fake += struct.pack("<III", SKIPPABLE_MAGIC, 4, 100) + b"\x00" * 8
        data = fake + ARCHIVE
        assert find_frame_header(data, 0) == len(fake)

    def test_none_when_no_header_fits(self):
        assert find_frame_header(ARCHIVE[HEADERS[-1] + 1 :], 0) is None
        # A header whose zstd magic is cut off by the end of the buffer does not count.
        assert find_frame_header(ARCHIVE[: HEADERS[1] + 14], HEADERS[1]) is None

    def test_split_frames_returns_complete_frames_only(self):
        frames = split_frames(ARCHIVE, HEADERS[1], 2)
        assert len(frames) == 2
        assert frames[0] == ARCHIVE[HEADERS[1] + 12 : HEADERS[2]]
        assert struct.unpack("<I", frames[1][:4])[0] == ZSTD_MAGIC
        # Cut the buffer inside the second frame: only the first is complete.
        assert len(split_frames(ARCHIVE[: HEADERS[3] - 5], HEADERS[1], 2)) == 1


class TestCompleteGames:
    def test_drops_the_pieces_at_both_ends(self):
        text = "rt of a game 1-0\n\n" + "\n\n".join(GAMES[:3]) + '\n\n[Event "Rated'
        assert complete_games(text) == GAMES[:3]

    def test_a_window_starting_on_a_game_still_drops_it(self):
        # Without the bytes before, a leading "[Event " cannot be told from a cut
        # that happened to land there, so the first piece always goes.
        text = "\n\n".join(GAMES[:4])
        assert complete_games(text) == GAMES[1:3]

    def test_no_separator_means_no_games(self):
        assert complete_games(GAMES[0]) == []


class TestReadWindow:
    def test_returns_exactly_the_games_inside_two_frames(self):
        offset = HEADERS[4] + 100  # inside frame 4
        window = read_window(_fetcher(ARCHIVE), offset, frames=2, fetch_bytes=3 * 1200)

        assert window.header_offset == HEADERS[5]
        assert window.frames == 2
        assert not window.short
        text_from, text_to = TEXT_STARTS[5], TEXT_STARTS[7]
        expected = _expected_games(text_from, text_to)
        assert expected  # the fixture must leave games to check
        assert window.games == expected

    def test_a_game_spanning_the_frame_boundary_is_whole(self):
        window = read_window(_fetcher(ARCHIVE), HEADERS[10] + 1, frames=2, fetch_bytes=3600)
        boundary = TEXT_STARTS[12]
        spanning = [
            g for g, s in zip(GAMES, GAME_STARTS, strict=True) if s < boundary < s + len(g.encode())
        ]
        assert len(spanning) == 1
        assert spanning[0] in window.games

    def test_short_fetch_decodes_the_complete_frames_it_has(self):
        offset = HEADERS[4] + 100
        fetch_bytes = (HEADERS[6] + HEADERS[7]) // 2 - offset  # cuts frame 6 in half
        window = read_window(_fetcher(ARCHIVE), offset, frames=2, fetch_bytes=fetch_bytes)
        assert window.frames == 1
        assert window.short
        assert window.games == _expected_games(TEXT_STARTS[5], TEXT_STARTS[6])

    def test_no_header_in_range_is_an_empty_short_window(self):
        window = read_window(_fetcher(ARCHIVE), HEADERS[3] + 20, frames=2, fetch_bytes=50)
        assert window.frames == 0
        assert window.short
        assert window.games == []


class TestIterWindows:
    def test_windows_come_back_in_order_at_their_offsets(self):
        windows = list(
            iter_windows(_fetcher(ARCHIVE), len(ARCHIVE), n_windows=8, frames=2, fetch_bytes=3600)
        )
        assert [w.index for w in windows] == list(range(8))
        assert [w.offset for w in windows] == window_offsets(len(ARCHIVE), 8)
        for w in windows:
            assert w.header_offset in HEADERS
            assert w.header_offset >= w.offset

    def test_never_more_than_the_worker_limit_in_flight(self):
        lock = threading.Lock()
        active = 0
        peak = 0

        def fetch(start: int, length: int) -> bytes:
            nonlocal active, peak
            with lock:
                active += 1
                peak = max(peak, active)
            time.sleep(0.02)
            with lock:
                active -= 1
            return ARCHIVE[start : start + length]

        windows = list(
            iter_windows(fetch, len(ARCHIVE), n_windows=12, frames=2, fetch_bytes=3600, workers=4)
        )
        assert len(windows) == 12
        assert 1 < peak <= 4

    def test_worker_limit_above_four_is_refused(self):
        with pytest.raises(ValueError, match="4"):
            list(iter_windows(_fetcher(ARCHIVE), len(ARCHIVE), n_windows=2, workers=5))
