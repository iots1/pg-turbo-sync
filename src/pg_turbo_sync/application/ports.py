"""Ports — the interfaces the application layer depends on.

These are :class:`typing.Protocol` definitions (structural typing), so concrete
adapters in the infrastructure layer satisfy them without importing anything from
this module. This is what keeps the dependency arrow pointing inward.

The engine is intentionally split into three operations — ``dump``, ``restore``
and ``discard`` — so the orchestrator can retry the restore phase against an
already-downloaded local archive without repeating the dump (revision #2).
"""

from __future__ import annotations

from typing import Protocol, runtime_checkable

from pg_turbo_sync.domain.models import (
    ConnectionConfig,
    PgVersion,
    ProgressEvent,
    RetainedDump,
    ServerInfo,
    TransferJob,
    TransferOptions,
)


@runtime_checkable
class ProgressSink(Protocol):
    """Receives progress/log events. Implementations must be thread-safe."""

    def emit(self, event: ProgressEvent) -> None: ...


@runtime_checkable
class CancellationToken(Protocol):
    """A cooperative cancellation signal, polled by long-running work."""

    @property
    def cancelled(self) -> bool: ...

    def raise_if_cancelled(self) -> None:
        """Raise :class:`TransferCancelledError` if cancellation was requested."""
        ...


@runtime_checkable
class ConnectionTester(Protocol):
    """Verifies a database is reachable and reports its server version.

    Implementations must apply a short connect timeout (5s, revision #3) so a
    dead host fails fast instead of blocking the worker thread.
    """

    def fetch_server_info(self, config: ConnectionConfig) -> ServerInfo: ...


@runtime_checkable
class TransferEngine(Protocol):
    """Performs dump and restore using PostgreSQL client tools.

    Uses directory-format archives so both phases can run in parallel (``-j``),
    which is impossible when piping pg_restore from stdin (revision #1).
    """

    def dump_version(self) -> PgVersion:
        """Major/minor version of the local ``pg_dump`` binary (pre-flight check)."""
        ...

    def dump(
        self,
        job: TransferJob,
        source_info: ServerInfo,
        sink: ProgressSink,
        cancel: CancellationToken,
    ) -> RetainedDump:
        """Run ``pg_dump -F d -j N`` into a fresh temp directory.

        Returns a :class:`RetainedDump` describing the on-disk archive. On failure
        raises :class:`DumpError` (or :class:`TransferCancelledError`) and removes
        its own partial directory — a failed dump is never resumable.
        """
        ...

    def restore(
        self,
        destination: ConnectionConfig,
        options: TransferOptions,
        dump: RetainedDump,
        sink: ProgressSink,
        cancel: CancellationToken,
    ) -> None:
        """Run ``pg_restore -F d -j N`` from ``dump`` into ``destination``.

        On failure raises :class:`RestoreError` (or :class:`TransferCancelledError`)
        but MUST NOT delete ``dump`` — the orchestrator keeps it for a retry.
        Returns ``None`` on success.
        """
        ...

    def discard(self, dump: RetainedDump) -> None:
        """Delete a retained archive directory. Best-effort; must not raise."""
        ...
