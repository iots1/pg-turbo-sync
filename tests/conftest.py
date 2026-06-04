"""Shared fakes and fixtures (no real DB or subprocess needed)."""

from __future__ import annotations

import pytest

from pg_turbo_sync.application.transfer_service import ThreadCancellationToken
from pg_turbo_sync.domain.models import (
    ConnectionConfig,
    PgVersion,
    ProgressEvent,
    RetainedDump,
    ServerInfo,
    TransferOptions,
)


# ---------------------------------------------------------------------------
# Builders
# ---------------------------------------------------------------------------
def _make_job_like(jobs: int = 4, **kwargs):
    from pg_turbo_sync.domain.models import TransferJob
    return TransferJob(
        source=make_config(dbname="src", password="secret"),
        destination=make_config(dbname="dst"),
        options=TransferOptions(jobs=jobs, **kwargs).normalized(),
    )


def make_config(**kwargs) -> ConnectionConfig:
    defaults = dict(host="localhost", port=5432, dbname="mydb",
                    user="admin", password="secret")
    return ConnectionConfig(**{**defaults, **kwargs})


def make_server_info(major: int = 16, minor: int = 0) -> ServerInfo:
    return ServerInfo(version=PgVersion(major, minor), raw_version=str(major * 10000))


def make_dump(path: str = "/tmp/fake_dump", jobs: int = 4) -> RetainedDump:
    return RetainedDump(path=path, source_label="admin@localhost:5432/mydb", jobs=jobs)


# ---------------------------------------------------------------------------
# Fakes
# ---------------------------------------------------------------------------
class FakeConnectionTester:
    def __init__(self, info: ServerInfo | None = None) -> None:
        self._info = info or make_server_info()
        self.calls: list[ConnectionConfig] = []

    def fetch_server_info(self, config: ConnectionConfig) -> ServerInfo:
        self.calls.append(config)
        return self._info


class FakeConnectionTesterRaises:
    def __init__(self, exc: Exception) -> None:
        self._exc = exc

    def fetch_server_info(self, config: ConnectionConfig) -> ServerInfo:
        raise self._exc


class FakeTransferEngine:
    """Engine that succeeds by default; override attributes to inject failures."""

    def __init__(
        self,
        dump_ver: PgVersion | None = None,
        dump_result: RetainedDump | None = None,
        dump_exc: Exception | None = None,
        restore_exc: Exception | None = None,
    ) -> None:
        self._dump_ver = dump_ver or PgVersion(18, 3)
        self._dump_result = dump_result or make_dump()
        self._dump_exc = dump_exc
        self._restore_exc = restore_exc
        self.dumped: list[tuple] = []
        self.restored: list[tuple] = []
        self.discarded: list[RetainedDump] = []

    def dump_version(self) -> PgVersion:
        return self._dump_ver

    def dump(self, job, source_info, sink, cancel):  # type: ignore[override]
        cancel.raise_if_cancelled()
        if self._dump_exc:
            raise self._dump_exc
        self.dumped.append((job, source_info))
        return self._dump_result

    def restore(self, destination, options, dump, sink, cancel):  # type: ignore[override]
        cancel.raise_if_cancelled()
        if self._restore_exc:
            raise self._restore_exc
        self.restored.append((destination, options, dump))

    def discard(self, dump: RetainedDump) -> None:
        self.discarded.append(dump)


class CaptureSink:
    def __init__(self) -> None:
        self.events: list[ProgressEvent] = []

    def emit(self, event: ProgressEvent) -> None:
        self.events.append(event)

    @property
    def messages(self) -> list[str]:
        return [e.message for e in self.events]
