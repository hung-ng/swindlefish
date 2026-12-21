"""Shared lifecycle management for long-lived UCI engine processes."""

from __future__ import annotations

import subprocess
import threading
import time
from collections.abc import Callable
from queue import Empty, Queue
from types import TracebackType
from typing import Generic, TypeVar

K = TypeVar("K")

DEFAULT_TIMEOUT = 30.0

# A ceiling on one `read_until` call, however much output arrives meanwhile.
#
# `timeout` alone cannot bound this: it applies per queued line, so an engine that
# keeps emitting `info` lines resets it indefinitely and the call never returns. That
# is not hypothetical — a full scan of `moves.parquet` wedged four times with
# Stockfish pinned at ~95% CPU and Python blocked in `Queue.get`, while the same
# positions searched in 0.02s in isolation. The stall is intermittent and survived
# both engine recycling and per-position retries, so the only reliable guard is a
# deadline measured against the wall clock rather than against inter-line silence.
DEFAULT_DEADLINE = 120.0


class UCIEngine:
    """One UCI subprocess held open across multiple positions."""

    def __init__(
        self,
        command: list[str],
        options: dict[str, str] | None = None,
        timeout: float = DEFAULT_TIMEOUT,
        deadline: float = DEFAULT_DEADLINE,
    ) -> None:
        self.command = command
        self.timeout = timeout
        self.deadline = deadline
        self._options = dict(options or {})
        self._start()

    def _start(self) -> None:
        self._process = subprocess.Popen(
            self.command,
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=subprocess.DEVNULL,
            text=True,
            bufsize=1,
        )
        self._lines: Queue[str] = Queue()
        self._reader = threading.Thread(target=self._pump, daemon=True)
        self._reader.start()

        try:
            self._handshake()
        except BaseException:
            self.close()
            raise

    def _handshake(self) -> None:
        self.send("uci")
        handshake = self.read_until("uciok")
        identity = next(
            (
                line.removeprefix("id name ").strip()
                for line in handshake
                if line.startswith("id name ")
            ),
            None,
        )
        if not identity:
            command = self.command[0]
            raise RuntimeError(f"engine {command} did not report a UCI identity")
        self.identity = identity
        for name, value in self._options.items():
            self.set_option(name, value)
        self.ready()

    def _pump(self) -> None:
        assert self._process.stdout is not None
        for line in self._process.stdout:
            self._lines.put(line.rstrip())

    @property
    def is_alive(self) -> bool:
        return self._process.poll() is None

    def send(self, command: str) -> None:
        if self._process.stdin is None or not self.is_alive:
            raise RuntimeError(f"engine {self.command[0]} is not running")
        self._process.stdin.write(command + "\n")
        self._process.stdin.flush()

    def read_until(self, token: str) -> list[str]:
        """Collect output through a line beginning with ``token``."""
        collected: list[str] = []
        expires_at = time.monotonic() + self.deadline
        while True:
            remaining = expires_at - time.monotonic()
            if remaining <= 0:
                raise TimeoutError(
                    f"engine {self.command[0]} did not produce {token!r} within "
                    f"{self.deadline}s ({len(collected)} lines received)"
                )
            try:
                line = self._lines.get(timeout=min(self.timeout, remaining))
            except Empty:
                # The wait is shortened to whatever is left of the deadline, so an
                # `Empty` here can mean either "the engine went quiet" or "the
                # deadline ran out mid-wait". Only the former is a silent engine.
                if time.monotonic() >= expires_at:
                    raise TimeoutError(
                        f"engine {self.command[0]} did not produce {token!r} within "
                        f"{self.deadline}s ({len(collected)} lines received)"
                    ) from None
                state = "exited" if not self.is_alive else "produced no output"
                raise TimeoutError(
                    f"engine {self.command[0]} {state} for {self.timeout}s "
                    f"while waiting for {token!r}"
                ) from None
            collected.append(line)
            if line.startswith(token):
                return collected

    def ready(self) -> None:
        self.send("isready")
        self.read_until("readyok")

    def set_option(self, name: str, value: str) -> None:
        self.send(f"setoption name {name} value {value}")

    def close(self) -> None:
        if not self.is_alive:
            return
        try:
            self.send("quit")
            self._process.wait(timeout=5)
        except (OSError, RuntimeError, subprocess.TimeoutExpired):
            self._process.kill()
            self._process.wait(timeout=5)

    def restart(self) -> None:
        """Replace the subprocess and repeat handshake and option setup."""
        self.close()
        self._start()

    def __enter__(self) -> UCIEngine:
        return self

    def __exit__(
        self,
        exc_type: type[BaseException] | None,
        exc: BaseException | None,
        tb: TracebackType | None,
    ) -> None:
        self.close()


class EnginePool(Generic[K]):
    """Warm UCI processes keyed by whatever distinguishes their configuration."""

    def __init__(self, factory: Callable[[K], UCIEngine]) -> None:
        self._factory = factory
        self._engines: dict[K, UCIEngine] = {}
        self._identities: set[str] = set()

    def get(self, key: K) -> UCIEngine:
        engine = self._engines.get(key)
        if engine is None or not engine.is_alive:
            engine = self._factory(key)
            self._engines[key] = engine
        self._identities.add(engine.identity)
        return engine

    @property
    def identities(self) -> set[str]:
        return self._identities | {engine.identity for engine in self._engines.values()}

    def close(self) -> None:
        for engine in self._engines.values():
            engine.close()
        self._engines.clear()

    def __enter__(self) -> EnginePool[K]:
        return self

    def __exit__(
        self,
        exc_type: type[BaseException] | None,
        exc: BaseException | None,
        tb: TracebackType | None,
    ) -> None:
        self.close()
