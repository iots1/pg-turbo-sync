"""Unit tests — domain models."""

from __future__ import annotations

import os
from datetime import datetime, timezone

import pytest

from pg_turbo_sync.domain.models import (
    SUBPROCESS_CONNECT_TIMEOUT,
    TEST_CONNECT_TIMEOUT,
    ConnectionConfig,
    PgVersion,
    RetainedDump,
    TransferOptions,
    TransferResult,
    JobStatus,
)


class TestPgVersion:
    def test_major_only_equality(self):
        assert PgVersion(16, 0) == PgVersion(16, 9)

    def test_ordering_by_major(self):
        assert PgVersion(15) < PgVersion(16)
        assert PgVersion(18) > PgVersion(16)

    def test_str(self):
        assert str(PgVersion(18, 3)) == "18.3"

    def test_hash_by_major(self):
        assert hash(PgVersion(16, 0)) == hash(PgVersion(16, 5))


class TestConnectionConfig:
    def test_cli_args_no_password(self):
        c = ConnectionConfig(host="h", port=5433, dbname="db", user="u", password="pw")
        args = c.cli_connection_args()
        assert "pw" not in " ".join(args)
        assert "--host" in args
        assert "h" in args

    def test_pgpassword_env_injects_password(self):
        c = ConnectionConfig(password="s3cret")
        env = c.pgpassword_env({})
        assert env["PGPASSWORD"] == "s3cret"

    def test_pgpassword_env_injects_connect_timeout(self):
        c = ConnectionConfig()
        env = c.pgpassword_env({})
        assert env["PGCONNECT_TIMEOUT"] == str(SUBPROCESS_CONNECT_TIMEOUT)

    def test_pgpassword_env_empty_password_not_set(self):
        c = ConnectionConfig(password="")
        env = c.pgpassword_env({})
        assert "PGPASSWORD" not in env

    def test_redacted_clears_password(self):
        c = ConnectionConfig(password="s3cret")
        assert c.redacted().password == ""

    def test_timeout_constants(self):
        assert TEST_CONNECT_TIMEOUT == 5
        assert SUBPROCESS_CONNECT_TIMEOUT == 15


class TestTransferOptions:
    def test_normalize_clamps_jobs(self):
        opts = TransferOptions(jobs=0).normalized()
        assert opts.jobs == 1

    def test_normalize_clamps_compression(self):
        opts = TransferOptions(compression=99).normalized()
        assert opts.compression == 9

    def test_normalize_if_exists_requires_clean(self):
        opts = TransferOptions(clean=False, if_exists=True).normalized()
        assert opts.if_exists is False


class TestTransferResult:
    _NOW = datetime.now(timezone.utc)

    def test_can_retry_restore_true(self):
        from tests.conftest import make_dump
        r = TransferResult(
            JobStatus.RESTORE_FAILED, self._NOW, self._NOW,
            retained_dump=make_dump(),
        )
        assert r.can_retry_restore is True

    def test_can_retry_restore_false_on_failed(self):
        r = TransferResult(JobStatus.FAILED, self._NOW, self._NOW)
        assert r.can_retry_restore is False

    def test_duration(self):
        from datetime import timedelta
        finish = datetime(2025, 1, 1, 0, 0, 10, tzinfo=timezone.utc)
        start  = datetime(2025, 1, 1, 0, 0, 0,  tzinfo=timezone.utc)
        r = TransferResult(JobStatus.COMPLETED, start, finish)
        assert r.duration_seconds == pytest.approx(10.0)
