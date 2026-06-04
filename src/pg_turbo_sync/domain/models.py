"""Domain models — immutable value objects and entities.

These types are pure: no I/O, no third-party imports. They describe *what* a
transfer is, not *how* it runs (that lives in the infrastructure layer).
"""

from __future__ import annotations

import os
from dataclasses import dataclass, field, replace
from datetime import datetime, timezone
from enum import Enum
from functools import total_ordering


def _utcnow() -> datetime:
    return datetime.now(timezone.utc)


# Resilience knobs (revision #3). The first bounds psycopg connection *tests*; the
# second is exported into pg_dump/pg_restore subprocess environments.
TEST_CONNECT_TIMEOUT = 5
SUBPROCESS_CONNECT_TIMEOUT = 15


# ---------------------------------------------------------------------------
# Versions
# ---------------------------------------------------------------------------
@total_ordering
@dataclass(frozen=True, slots=True)
class PgVersion:
    """A PostgreSQL version, compared by major number.

    PostgreSQL compatibility for dump/restore is governed by the *major* version
    (e.g. 16, 17, 18), so equality/ordering here deliberately ignores ``minor``.
    """

    major: int
    minor: int = 0

    def __str__(self) -> str:
        return f"{self.major}.{self.minor}"

    def __eq__(self, other: object) -> bool:
        if not isinstance(other, PgVersion):
            return NotImplemented
        return self.major == other.major

    def __lt__(self, other: object) -> bool:
        if not isinstance(other, PgVersion):
            return NotImplemented
        return self.major < other.major

    def __hash__(self) -> int:
        return hash(self.major)


@dataclass(frozen=True, slots=True)
class ServerInfo:
    """Facts discovered about a live database during the connection test."""

    version: PgVersion
    raw_version: str


# ---------------------------------------------------------------------------
# Connection + options
# ---------------------------------------------------------------------------
@dataclass(frozen=True, slots=True)
class ConnectionConfig:
    """Everything needed to reach one PostgreSQL database.

    The password is kept here but is *never* placed on a command line or logged;
    callers pass it to child processes through the ``PGPASSWORD`` environment
    variable (see :meth:`pgpassword_env`).
    """

    host: str = "localhost"
    port: int = 5432
    dbname: str = ""
    user: str = ""
    password: str = ""
    sslmode: str = "prefer"

    def libpq_keywords(self) -> dict[str, str]:
        """Connection keywords suitable for psycopg / libpq (password included)."""
        kw = {
            "host": self.host,
            "port": str(self.port),
            "dbname": self.dbname,
            "user": self.user,
            "sslmode": self.sslmode,
        }
        if self.password:
            kw["password"] = self.password
        return kw

    def cli_connection_args(self) -> list[str]:
        """Argv fragments for pg_dump/pg_restore — password intentionally absent."""
        return [
            "--host", self.host,
            "--port", str(self.port),
            "--username", self.user,
            "--dbname", self.dbname,
        ]

    def pgpassword_env(self, base: dict[str, str] | None = None) -> dict[str, str]:
        """A child-process environment carrying the password out-of-band.

        Also injects ``PGCONNECT_TIMEOUT=15`` so a stalled pg_dump/pg_restore
        connection fails fast instead of hanging the UI (revision #3).
        """
        env = dict(base if base is not None else os.environ)
        if self.password:
            env["PGPASSWORD"] = self.password
        env["PGCONNECT_TIMEOUT"] = str(SUBPROCESS_CONNECT_TIMEOUT)
        return env

    def redacted(self) -> ConnectionConfig:
        """Copy with the password stripped — safe to log or persist."""
        return replace(self, password="")

    def label(self) -> str:
        return f"{self.user}@{self.host}:{self.port}/{self.dbname}"


@dataclass(frozen=True, slots=True)
class TransferOptions:
    """Tunables that shape how the dump/restore runs."""

    jobs: int = field(default_factory=lambda: os.cpu_count() or 1)
    compression: int = 3            # pg_dump -Z, 0..9
    no_owner: bool = True           # --no-owner
    no_privileges: bool = True      # --no-privileges
    clean: bool = True              # pg_restore --clean
    if_exists: bool = True          # pg_restore --if-exists (needs clean)
    workdir_root: str | None = None  # where to create the temp archive dir

    def normalized(self) -> TransferOptions:
        """Clamp values into valid ranges and resolve dependent flags."""
        jobs = max(1, self.jobs)
        compression = min(9, max(0, self.compression))
        if_exists = self.if_exists and self.clean
        return replace(
            self, jobs=jobs, compression=compression, if_exists=if_exists
        )


# ---------------------------------------------------------------------------
# Job + progress
# ---------------------------------------------------------------------------
@dataclass(frozen=True, slots=True)
class TransferJob:
    """A unit of work: copy ``source`` into ``destination`` using ``options``."""

    source: ConnectionConfig
    destination: ConnectionConfig
    options: TransferOptions = field(default_factory=TransferOptions)


class JobStatus(str, Enum):
    PENDING = "pending"
    VALIDATING = "validating"
    DUMPING = "dumping"
    RESTORING = "restoring"
    COMPLETED = "completed"
    FAILED = "failed"             # non-resumable (validation/dump failed) — dump discarded
    RESTORE_FAILED = "restore_failed"  # resumable — local dump retained for retry (rev #2)
    CANCELLED = "cancelled"


class Stage(str, Enum):
    """Coarse phases emitted as progress, in execution order."""

    VALIDATING = "validating"
    PREFLIGHT = "preflight"
    DUMPING = "dumping"
    RESTORING = "restoring"
    CLEANUP = "cleanup"
    DONE = "done"


class LogLevel(str, Enum):
    INFO = "info"
    WARNING = "warning"
    ERROR = "error"


@dataclass(frozen=True, slots=True)
class ProgressEvent:
    """A single thread-safe progress/log message sent from worker to UI."""

    stage: Stage
    message: str
    level: LogLevel = LogLevel.INFO
    fraction: float | None = None  # 0.0..1.0 when a meaningful ratio is known
    timestamp: datetime = field(default_factory=_utcnow)


@dataclass(frozen=True, slots=True)
class RetainedDump:
    """A completed local directory-format archive kept on disk for reuse.

    Produced by the dump phase. If the *restore* phase later fails, this is kept
    (not deleted) so the user can "Retry Restore" without re-downloading from the
    source (revision #2). It is discarded only on full success or user cancel.
    """

    path: str
    source_label: str
    jobs: int
    created_at: datetime = field(default_factory=_utcnow)


@dataclass(frozen=True, slots=True)
class TransferResult:
    """Outcome of a finished (or aborted) transfer."""

    status: JobStatus
    started_at: datetime
    finished_at: datetime
    error: str | None = None
    # Set only when status is RESTORE_FAILED: the local dump available for retry.
    retained_dump: RetainedDump | None = None

    @property
    def succeeded(self) -> bool:
        return self.status is JobStatus.COMPLETED

    @property
    def can_retry_restore(self) -> bool:
        return (
            self.status is JobStatus.RESTORE_FAILED and self.retained_dump is not None
        )

    @property
    def duration_seconds(self) -> float:
        return (self.finished_at - self.started_at).total_seconds()
