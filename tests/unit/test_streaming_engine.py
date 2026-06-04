"""Unit tests — DirectoryFormatEngine (subprocess mocked)."""

from __future__ import annotations

import subprocess
from unittest.mock import MagicMock, call, patch

import pytest

from pg_turbo_sync.domain.errors import DumpError, RestoreError
from pg_turbo_sync.domain.models import PgVersion, TransferOptions
from pg_turbo_sync.infrastructure import pg_tooling
from pg_turbo_sync.infrastructure.streaming_engine import (
    DirectoryFormatEngine,
    _build_dump_cmd,
    _build_restore_cmd,
)
from tests.conftest import CaptureSink, ThreadCancellationToken, make_config, make_dump


def _no_cancel():
    tok = ThreadCancellationToken()
    return tok


# ---------------------------------------------------------------------------
# Command builder tests (pure, no subprocess)
# ---------------------------------------------------------------------------
class TestBuildDumpCmd:
    def test_contains_format_directory(self):
        from tests.conftest import make_config, _make_job_like
        job = _make_job_like()
        cmd = _build_dump_cmd("/usr/bin/pg_dump", job, job.options, "/tmp/out")
        assert "--format=directory" in cmd

    def test_jobs_flag(self):
        from tests.conftest import _make_job_like
        job = _make_job_like(jobs=8)
        cmd = _build_dump_cmd("/usr/bin/pg_dump", job, job.options, "/tmp/out")
        assert "--jobs=8" in cmd

    def test_no_owner_flag(self):
        from tests.conftest import _make_job_like
        job = _make_job_like()
        cmd = _build_dump_cmd("/usr/bin/pg_dump", job, job.options, "/tmp/out")
        assert "--no-owner" in cmd

    def test_no_password_in_cmd(self):
        from tests.conftest import _make_job_like
        job = _make_job_like()
        cmd = _build_dump_cmd("/usr/bin/pg_dump", job, job.options, "/tmp/out")
        assert "secret" not in " ".join(cmd)


class TestBuildRestoreCmd:
    def test_contains_format_directory(self):
        opts = TransferOptions()
        cmd = _build_restore_cmd("/usr/bin/pg_restore", make_config(), opts, "/tmp/dump")
        assert "--format=directory" in cmd

    def test_jobs_flag(self):
        opts = TransferOptions(jobs=6)
        cmd = _build_restore_cmd("/usr/bin/pg_restore", make_config(), opts, "/tmp/dump")
        assert "--jobs=6" in cmd

    def test_dump_dir_appended_last(self):
        opts = TransferOptions()
        cmd = _build_restore_cmd("/usr/bin/pg_restore", make_config(), opts, "/tmp/dump")
        assert cmd[-1] == "/tmp/dump"

    def test_clean_and_if_exists(self):
        opts = TransferOptions(clean=True, if_exists=True).normalized()
        cmd = _build_restore_cmd("/usr/bin/pg_restore", make_config(), opts, "/tmp/dump")
        assert "--clean" in cmd
        assert "--if-exists" in cmd


# ---------------------------------------------------------------------------
# Subprocess integration (mocked)
# ---------------------------------------------------------------------------
def _make_proc(returncode: int = 0) -> MagicMock:
    proc = MagicMock()
    proc.returncode = returncode
    proc.poll.return_value = returncode
    proc.wait.return_value = returncode
    proc.stderr = iter([])
    proc.stdout = MagicMock()
    return proc


class TestDumpPhase:
    def test_success_returns_retained_dump(self, tmp_path):
        pg_tooling.local_pg_dump_version.cache_clear()
        engine = DirectoryFormatEngine()
        proc = _make_proc(0)

        with patch("shutil.which", return_value="/usr/bin/pg_dump"), \
             patch("subprocess.Popen", return_value=proc), \
             patch("tempfile.mkdtemp", return_value=str(tmp_path / "dump")):
            import os; os.makedirs(str(tmp_path / "dump"), exist_ok=True)
            from tests.conftest import _make_job_like
            job = _make_job_like()
            from pg_turbo_sync.infrastructure import pg_tooling as tl
            tl.local_pg_dump_version.cache_clear()
            with patch.object(tl, "local_pg_dump_version", return_value=PgVersion(18, 3)):
                dump = engine.dump(job, MagicMock(), CaptureSink(), _no_cancel())
        assert dump.path == str(tmp_path / "dump")

    def test_nonzero_exit_raises_dump_error(self, tmp_path):
        engine = DirectoryFormatEngine()
        proc = _make_proc(1)

        with patch("shutil.which", return_value="/usr/bin/pg_dump"), \
             patch("subprocess.Popen", return_value=proc), \
             patch("tempfile.mkdtemp", return_value=str(tmp_path / "d")), \
             patch("shutil.rmtree"):
            import os; os.makedirs(str(tmp_path / "d"), exist_ok=True)
            from tests.conftest import _make_job_like
            with pytest.raises(DumpError):
                engine.dump(_make_job_like(), MagicMock(), CaptureSink(), _no_cancel())


class TestRestorePhase:
    def test_success_returns_none(self):
        engine = DirectoryFormatEngine()
        proc = _make_proc(0)

        with patch("shutil.which", return_value="/usr/bin/pg_restore"), \
             patch("subprocess.Popen", return_value=proc):
            engine.restore(
                make_config(), TransferOptions().normalized(),
                make_dump(), CaptureSink(), _no_cancel(),
            )

    def test_nonzero_exit_raises_restore_error(self):
        engine = DirectoryFormatEngine()
        proc = _make_proc(1)

        with patch("shutil.which", return_value="/usr/bin/pg_restore"), \
             patch("subprocess.Popen", return_value=proc):
            with pytest.raises(RestoreError):
                engine.restore(
                    make_config(), TransferOptions().normalized(),
                    make_dump(), CaptureSink(), _no_cancel(),
                )

    def test_restore_error_does_not_delete_dump(self, tmp_path):
        dump_dir = tmp_path / "dump"
        dump_dir.mkdir()
        engine = DirectoryFormatEngine()
        proc = _make_proc(1)

        with patch("shutil.which", return_value="/usr/bin/pg_restore"), \
             patch("subprocess.Popen", return_value=proc):
            with pytest.raises(RestoreError):
                engine.restore(
                    make_config(), TransferOptions().normalized(),
                    make_dump(path=str(dump_dir)), CaptureSink(), _no_cancel(),
                )
        # Directory must still exist after a restore failure (phase recovery)
        assert dump_dir.exists()
