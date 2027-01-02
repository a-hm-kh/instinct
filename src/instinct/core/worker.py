"""Bounded polling worker for the local durable task queue.

Run one worker process per database. Task claims are still serialized by
TaskStore's SQLite transaction; this loop deliberately does not spawn threads.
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
        self._lock = threading.Lock()

    @property
    def started(self) -> bool:
        return self._started

    def start(self, *, recover_interrupted: bool = True) -> int:
        """Start the worker lifecycle and optionally recover stale running tasks.

        This recovery operation assumes this is the only worker process using
        the database. Multi-process lease coordination is not implemented.
        """
        with self._lock:
            if self._started:
                return 0
            recovered = self._store.recover_interrupted() if recover_interrupted else 0
            self._stop_requested.clear()
            self._started = True
            return recovered

    def run_once(self) -> dict[str, Any] | None:
        if not self._started:
            raise RuntimeError("worker must be started before polling")
        return self._runner.run_next()

    def run_forever(self, stop_event: threading.Event) -> None:
        """Poll until stop_event is set; idle waits are interruptible."""
        if not self._started:
            self.start()
        while not stop_event.is_set() and not self._stop_requested.is_set():
            task = self.run_once()
            if task is None:
                stop_event.wait(self._poll_interval_seconds)

    def stop(self) -> None:
        """Stop accepting new work; an in-flight handler is not forcibly killed."""
        self._stop_requested.set()
        with self._lock:
            self._started = False
