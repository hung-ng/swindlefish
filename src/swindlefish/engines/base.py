"""Shared lifecycle management for long-lived UCI engine processes."""

from __future__ import annotations

import subprocess
import threading
from collections.abc import Callable
from queue import Empty, Queue
from types import TracebackType
from typing import Generic, TypeVar

K = TypeVar("K")

DEFAULT_TIMEOUT = 30.0


class UCIEngine:
    """One UCI subprocess held open across multiple positions."""

    def __init__(
        self,
        command: list[str],
        options: dict[str, str] | None = None,
        timeout: float = DEFAULT_TIMEOUT,
    ) -> None:
        self.command = command
        self.timeout = timeout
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

        self.send("uci")
        self.read_until("uciok")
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
        while True:
            try:
                line = self._lines.get(timeout=self.timeout)
            except Empty:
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

    def get(self, key: K) -> UCIEngine:
        engine = self._engines.get(key)
        if engine is None or not engine.is_alive:
            engine = self._factory(key)
            self._engines[key] = engine
        return engine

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
