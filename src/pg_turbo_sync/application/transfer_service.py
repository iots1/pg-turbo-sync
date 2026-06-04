"""TransferService — orchestrates one full database copy.

Flow:
  1. Normalize options
  2. Test source + destination connectivity
  3. Pre-flight: local pg_dump major >= source server major
  4. Dump  → RetainedDump  (failure here cleans up and returns FAILED)
  5. Restore from RetainedDump  (failure keeps dump → RESTORE_FAILED / retryable)
  6. Discard dump on success or cancellation
"""

from __future__ import annotations

import threading
from datetime import datetime, timezone

from pg_turbo_sync.application.ports import ConnectionTester, ProgressSink, TransferEngine
from pg_turbo_sync.domain.errors import (
    DumpError,
    PgTurboSyncError,
    RestoreError,
    TransferCancelledError,
    VersionMismatchError,
)
from pg_turbo_sync.domain.models import (
    JobStatus,
    LogLevel,
    ProgressEvent,
    RetainedDump,
    Stage,
    TransferJob,
    TransferResult,
)


def _utcnow() -> datetime:
    return datetime.now(timezone.utc)


class ThreadCancellationToken:
    """Thread-safe cancellation signal: UI calls ``cancel()``, worker polls ``cancelled``."""

    __slots__ = ("_event",)

    def __init__(self) -> None:
        self._event = threading.Event()

    def cancel(self) -> None:
        self._event.set()

    @property
    def cancelled(self) -> bool:
        return self._event.is_set()

    def raise_if_cancelled(self) -> None:
        if self._event.is_set():
            raise TransferCancelledError("Transfer cancelled by user.")


class TransferService:
    """Coordinates a :class:`TransferJob` end-to-end, returning a :class:`TransferResult`."""

    def __init__(self, tester: ConnectionTester, engine: TransferEngine) -> None:
        self._tester = tester
        self._engine = engine

    # ------------------------------------------------------------------
    # Primary entry point
    # ------------------------------------------------------------------
    def run(
        self,
        job: TransferJob,
        sink: ProgressSink,
        cancel: ThreadCancellationToken,
    ) -> TransferResult:
        started_at = _utcnow()
        job = _normalize(job)

        try:
            source_info = self._validate_and_preflight(job, sink, cancel)
        except TransferCancelledError:
            return TransferResult(JobStatus.CANCELLED, started_at, _utcnow())
        except PgTurboSyncError as exc:
            self._emit(sink, Stage.DONE, str(exc), level=LogLevel.ERROR)
            return TransferResult(JobStatus.FAILED, started_at, _utcnow(), error=str(exc))

        # --- dump phase ---------------------------------------------------
        cancel.raise_if_cancelled()
        try:
            dump = self._engine.dump(job, source_info, sink, cancel)
        except TransferCancelledError:
            self._emit(sink, Stage.CLEANUP, "Cancelled during dump.", level=LogLevel.WARNING)
            return TransferResult(JobStatus.CANCELLED, started_at, _utcnow())
        except DumpError as exc:
            self._emit(sink, Stage.DONE, str(exc), level=LogLevel.ERROR)
            return TransferResult(JobStatus.FAILED, started_at, _utcnow(), error=str(exc))

        # --- restore phase ------------------------------------------------
        return self._restore_phase(job, dump, sink, cancel, started_at)

    # ------------------------------------------------------------------
    # Retry entry point — called when TransferResult.can_retry_restore is True
    # ------------------------------------------------------------------
    def retry_restore(
        self,
        job: TransferJob,
        dump: RetainedDump,
        sink: ProgressSink,
        cancel: ThreadCancellationToken,
    ) -> TransferResult:
        """Re-run only the restore step against an already-downloaded local dump."""
        started_at = _utcnow()
        job = _normalize(job)

        self._emit(sink, Stage.VALIDATING, "Testing destination connection for retry…")
        try:
            cancel.raise_if_cancelled()
            self._tester.fetch_server_info(job.destination)
        except TransferCancelledError:
            return TransferResult(JobStatus.CANCELLED, started_at, _utcnow())
        except PgTurboSyncError as exc:
            self._emit(sink, Stage.DONE, str(exc), level=LogLevel.ERROR)
            return TransferResult(
                JobStatus.RESTORE_FAILED, started_at, _utcnow(),
                error=str(exc), retained_dump=dump,
            )

        return self._restore_phase(job, dump, sink, cancel, started_at)

    # ------------------------------------------------------------------
    # Shared restore logic
    # ------------------------------------------------------------------
    def _restore_phase(
        self,
        job: TransferJob,
        dump: RetainedDump,
        sink: ProgressSink,
        cancel: ThreadCancellationToken,
        started_at: datetime,
    ) -> TransferResult:
        try:
            self._engine.restore(job.destination, job.options, dump, sink, cancel)
        except TransferCancelledError:
            self._emit(sink, Stage.CLEANUP, "Cancelled during restore.", level=LogLevel.WARNING)
            self._engine.discard(dump)
            return TransferResult(JobStatus.CANCELLED, started_at, _utcnow())
        except RestoreError as exc:
            # Keep dump alive — user can retry restore without re-dumping.
            self._emit(sink, Stage.DONE, str(exc), level=LogLevel.ERROR)
            self._emit(
                sink, Stage.DONE,
                "Local dump retained at: " + dump.path,
                level=LogLevel.WARNING,
            )
            return TransferResult(
                JobStatus.RESTORE_FAILED, started_at, _utcnow(),
                error=str(exc), retained_dump=dump,
            )

        self._engine.discard(dump)
        self._emit(sink, Stage.DONE, "Transfer completed successfully.")
        return TransferResult(JobStatus.COMPLETED, started_at, _utcnow())

    # ------------------------------------------------------------------
    def _validate_and_preflight(self, job: TransferJob, sink: ProgressSink,
                                 cancel: ThreadCancellationToken):
        self._emit(sink, Stage.VALIDATING, "Testing source connection…")
        cancel.raise_if_cancelled()
        source_info = self._tester.fetch_server_info(job.source)

        self._emit(sink, Stage.VALIDATING, "Testing destination connection…")
        cancel.raise_if_cancelled()
        self._tester.fetch_server_info(job.destination)

        cancel.raise_if_cancelled()
        dump_ver = self._engine.dump_version()
        self._emit(
            sink, Stage.PREFLIGHT,
            f"pg_dump {dump_ver} / source server {source_info.version}",
        )
        if dump_ver < source_info.version:
            raise VersionMismatchError(
                f"Local pg_dump ({dump_ver}) is older than source server "
                f"({source_info.version}). Upgrade PostgreSQL client tools."
            )
        return source_info

    @staticmethod
    def _emit(sink: ProgressSink, stage: Stage, message: str,
              *, level: LogLevel = LogLevel.INFO) -> None:
        sink.emit(ProgressEvent(stage=stage, message=message, level=level))


def _normalize(job: TransferJob) -> TransferJob:
    return TransferJob(
        source=job.source,
        destination=job.destination,
        options=job.options.normalized(),
    )
