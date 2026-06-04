"""Unit tests — TransferService (all infra faked, no DB/subprocess)."""

from __future__ import annotations

import pytest

from pg_turbo_sync.application.transfer_service import ThreadCancellationToken, TransferService
from pg_turbo_sync.domain.errors import (
    ConnectionTestError,
    DumpError,
    RestoreError,
    VersionMismatchError,
)
from pg_turbo_sync.domain.models import JobStatus, PgVersion, TransferJob, TransferOptions
from tests.conftest import (
    CaptureSink,
    FakeConnectionTester,
    FakeConnectionTesterRaises,
    FakeTransferEngine,
    make_config,
    make_dump,
    make_server_info,
)


def _make_job(**kwargs) -> TransferJob:
    return TransferJob(
        source=make_config(dbname="src"),
        destination=make_config(dbname="dst"),
        options=TransferOptions(**kwargs),
    )


def _run(service, job=None, cancel=None):
    sink = CaptureSink()
    cancel = cancel or ThreadCancellationToken()
    result = service.run(job or _make_job(), sink, cancel)
    return result, sink


class TestHappyPath:
    def test_completed_status(self):
        svc = TransferService(FakeConnectionTester(), FakeTransferEngine())
        result, _ = _run(svc)
        assert result.status is JobStatus.COMPLETED
        assert result.succeeded

    def test_dump_then_discard_called(self):
        engine = FakeTransferEngine()
        svc = TransferService(FakeConnectionTester(), engine)
        _run(svc)
        assert len(engine.dumped) == 1
        assert len(engine.restored) == 1
        assert len(engine.discarded) == 1

    def test_progress_events_emitted(self):
        svc = TransferService(FakeConnectionTester(), FakeTransferEngine())
        _, sink = _run(svc)
        assert any("source" in m.lower() for m in sink.messages)
        assert any("destination" in m.lower() for m in sink.messages)
        assert any("completed" in m.lower() for m in sink.messages)


class TestPreflightVersionCheck:
    def test_older_dump_raises(self):
        # pg_dump 15 < server 18 → VersionMismatchError
        engine = FakeTransferEngine(dump_ver=PgVersion(15))
        tester = FakeConnectionTester(make_server_info(major=18))
        svc = TransferService(tester, engine)
        result, sink = _run(svc)
        assert result.status is JobStatus.FAILED
        assert any("15" in m for m in sink.messages)
        assert any("18" in m for m in sink.messages)

    def test_equal_major_passes(self):
        engine = FakeTransferEngine(dump_ver=PgVersion(18, 3))
        tester = FakeConnectionTester(make_server_info(major=18, minor=0))
        svc = TransferService(tester, engine)
        result, _ = _run(svc)
        assert result.succeeded

    def test_newer_dump_passes(self):
        engine = FakeTransferEngine(dump_ver=PgVersion(19))
        tester = FakeConnectionTester(make_server_info(major=18))
        svc = TransferService(tester, engine)
        result, _ = _run(svc)
        assert result.succeeded


class TestConnectionFailures:
    def test_source_conn_error(self):
        tester = FakeConnectionTesterRaises(ConnectionTestError("refused"))
        svc = TransferService(tester, FakeTransferEngine())
        result, _ = _run(svc)
        assert result.status is JobStatus.FAILED
        assert result.error is not None

    def test_dest_conn_error(self):
        call_count = 0

        class PartialTester:
            def fetch_server_info(self, config):
                nonlocal call_count
                call_count += 1
                if call_count >= 2:
                    raise ConnectionTestError("dest refused")
                return make_server_info()

        svc = TransferService(PartialTester(), FakeTransferEngine())
        result, _ = _run(svc)
        assert result.status is JobStatus.FAILED


class TestPhaseRecovery:
    def test_restore_failure_returns_restore_failed(self):
        dump = make_dump()
        engine = FakeTransferEngine(
            dump_result=dump,
            restore_exc=RestoreError("network dropped"),
        )
        svc = TransferService(FakeConnectionTester(), engine)
        result, sink = _run(svc)
        assert result.status is JobStatus.RESTORE_FAILED
        assert result.can_retry_restore
        assert result.retained_dump is dump
        # dump must NOT be discarded on restore failure
        assert dump not in engine.discarded

    def test_restore_failure_retains_dump_path_in_log(self):
        dump = make_dump(path="/tmp/my_dump")
        engine = FakeTransferEngine(
            dump_result=dump,
            restore_exc=RestoreError("net drop"),
        )
        svc = TransferService(FakeConnectionTester(), engine)
        _, sink = _run(svc)
        assert any("/tmp/my_dump" in m for m in sink.messages)

    def test_dump_failure_is_not_retryable(self):
        engine = FakeTransferEngine(dump_exc=DumpError("disk full"))
        svc = TransferService(FakeConnectionTester(), engine)
        result, _ = _run(svc)
        assert result.status is JobStatus.FAILED
        assert not result.can_retry_restore

    def test_retry_restore_succeeds(self):
        dump = make_dump()
        engine = FakeTransferEngine()
        svc = TransferService(FakeConnectionTester(), engine)
        sink = CaptureSink()
        cancel = ThreadCancellationToken()
        result = svc.retry_restore(_make_job(), dump, sink, cancel)
        assert result.succeeded
        assert len(engine.discarded) == 1


class TestCancellation:
    def test_cancel_before_start(self):
        cancel = ThreadCancellationToken()
        cancel.cancel()
        svc = TransferService(FakeConnectionTester(), FakeTransferEngine())
        result, _ = _run(svc, cancel=cancel)
        assert result.status is JobStatus.CANCELLED

    def test_discard_called_on_cancel_during_restore(self):
        dump = make_dump()

        class CancelOnRestore:
            def fetch_server_info(self, cfg):
                return make_server_info()

        class CancelEngine:
            def dump_version(self):
                return PgVersion(18)

            def dump(self, job, source_info, sink, cancel):
                return dump

            def restore(self, dest, opts, d, sink, cancel):
                from pg_turbo_sync.domain.errors import TransferCancelledError
                raise TransferCancelledError("cancelled")

            discarded: list = []

            def discard(self, d):
                self.discarded.append(d)

        engine = CancelEngine()
        svc = TransferService(CancelOnRestore(), engine)
        result, _ = _run(svc)
        assert result.status is JobStatus.CANCELLED
        assert dump in engine.discarded
