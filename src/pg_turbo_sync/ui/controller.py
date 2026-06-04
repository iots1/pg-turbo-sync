"""Controller — bridges UI events ↔ TransferService on a background thread.

The UI thread NEVER blocks:
  - It pushes a job onto a worker thread.
  - The worker emits ProgressEvents into a thread-safe queue.Queue.
  - A recurring ``root.after(100, _drain)`` call drains the queue on the UI thread.
"""

from __future__ import annotations

import queue
import threading
from typing import Callable

from pg_turbo_sync.application.transfer_service import ThreadCancellationToken, TransferService
from pg_turbo_sync.domain.models import (
    ProgressEvent,
    RetainedDump,
    TransferJob,
    TransferResult,
)


ResultCallback = Callable[[TransferResult], None]
EventCallback  = Callable[[ProgressEvent], None]


class _QueueSink:
    """ProgressSink that pushes events into a thread-safe queue."""

    def __init__(self, q: queue.Queue[ProgressEvent]) -> None:
        self._q = q

    def emit(self, event: ProgressEvent) -> None:
        self._q.put_nowait(event)


class TransferController:
    """Manages the lifecycle of one transfer or retry-restore operation."""

    def __init__(self, service: TransferService) -> None:
        self._service = service
        self._cancel_token: ThreadCancellationToken | None = None
        self._thread: threading.Thread | None = None
        self._queue: queue.Queue[ProgressEvent] = queue.Queue()

    # ------------------------------------------------------------------
    @property
    def running(self) -> bool:
        return self._thread is not None and self._thread.is_alive()

    def cancel(self) -> None:
        if self._cancel_token:
            self._cancel_token.cancel()

    # ------------------------------------------------------------------
    def start(
        self,
        job: TransferJob,
        on_event: EventCallback,
        on_done: ResultCallback,
    ) -> None:
        if self.running:
            return
        self._cancel_token = ThreadCancellationToken()
        self._queue = queue.Queue()
        sink = _QueueSink(self._queue)

        def _worker() -> None:
            result = self._service.run(job, sink, self._cancel_token)  # type: ignore[arg-type]
            self._queue.put_nowait(None)  # sentinel
            on_done(result)

        self._thread = threading.Thread(target=_worker, daemon=True)
        self._thread.start()
        self._schedule_drain(on_event)

    def retry_restore(
        self,
        job: TransferJob,
        dump: RetainedDump,
        on_event: EventCallback,
        on_done: ResultCallback,
    ) -> None:
        if self.running:
            return
        self._cancel_token = ThreadCancellationToken()
        self._queue = queue.Queue()
        sink = _QueueSink(self._queue)

        def _worker() -> None:
            result = self._service.retry_restore(job, dump, sink, self._cancel_token)  # type: ignore[arg-type]
            self._queue.put_nowait(None)
            on_done(result)

        self._thread = threading.Thread(target=_worker, daemon=True)
        self._thread.start()
        self._schedule_drain(on_event)

    # ------------------------------------------------------------------
    def _schedule_drain(self, on_event: EventCallback) -> None:
        """Drain the event queue on the UI thread via Tkinter's after() mechanism."""
        import tkinter as tk
        root = tk._default_root  # type: ignore[attr-defined]
        if root is None:
            return

        def _drain() -> None:
            try:
                while True:
                    evt = self._queue.get_nowait()
                    if evt is None:   # sentinel — worker finished
                        return
                    on_event(evt)
            except queue.Empty:
                pass
            if self.running:
                root.after(100, _drain)

        root.after(100, _drain)
