"""Domain error hierarchy.

Every failure the application can surface is one of these. The UI/controller only
needs to know about :class:`PgTurboSyncError` to render a friendly message, while
specific subclasses let the orchestration layer react to particular conditions.
"""

from __future__ import annotations


class PgTurboSyncError(Exception):
    """Base class for all expected (handled) application errors."""


class ToolNotFoundError(PgTurboSyncError):
    """A required PostgreSQL client binary (pg_dump/pg_restore) was not found."""


class VersionMismatchError(PgTurboSyncError):
    """The local ``pg_dump`` is older than the source server's major version.

    An older ``pg_dump`` cannot reliably dump a newer server, so the transfer is
    aborted during the pre-flight check.
    """


class ConnectionTestError(PgTurboSyncError):
    """Could not connect to (or query) a source/destination database."""


class DumpError(PgTurboSyncError):
    """``pg_dump`` exited with a non-zero status."""


class RestoreError(PgTurboSyncError):
    """``pg_restore`` exited with a non-zero status."""


class TransferCancelledError(PgTurboSyncError):
    """The user cancelled the transfer before it completed."""
