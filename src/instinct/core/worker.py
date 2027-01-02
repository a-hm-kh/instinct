"""Bounded polling worker for the local durable task queue.

Run one worker process per database. This loop does not spawn worker threads.
"""
from __future__ import annotations

import threading
from typing import Any

from instinct.core.task_runner import TaskRunner
from instinct.core.task_store import TaskStore


class WorkerLoop:
    """Recover interrupted tasks once, then poll without a busy loop."""

    def __init__(
        self,
        store: TaskStore,
        runner: TaskRunner,
        *,
        poll_interval_seconds: float = 2.0,
    ) -> None:
        if poll_interval_seconds <= 0:
            raise ValueError("poll_interval_seconds must be positive")
        self._store = store
        self._runner = runner
        self._poll_interval_seconds = poll_interval_seconds
        self._started = False
        self._stop_requested = threading.Event()
        self._lock = threading.RLock()

    @property
    def started(self) -> bool:
        with self._lock:
            return self._started

    def start(self, *, recover_interrupted: bool = True) -> int:
        """Start once and optionally recover stale running tasks."""
        with self._lock:
            if self._started:
                return 0
            recovered = self._store.recover_interrupted() if recover_interrupted else 0
            self._stop_requested.clear()
            self._started = True
            return recovered

    def run_once(self) -> dict[str, Any] | None:
        with self._lock:
            if not self._started:
                raise RuntimeError("worker must be started before polling")
        return self._runner.run_next()

    def run_forever(self, stop_event: threading.Event | None = None) -> None:
        """Poll until either stop signal is set; always release lifecycle state."""
        if not self.started:
            self.start()
        try:
            while not self._stop_requested.is_set():
                if stop_event is not None and stop_event.is_set():
                    break
                task = self.run_once()
                if task is None:
                    self._stop_requested.wait(self._poll_interval_seconds)
        finally:
            with self._lock:
                self._started = False

    def stop(self) -> None:
        """Request graceful stop; never forcibly interrupts an active handler."""
        self._stop_requested.set()
