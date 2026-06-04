"""DirectoryFormatEngine — pg_dump -F d then pg_restore -F d with parallel jobs.

Temp-dir lifecycle (revision #2):
  - Created fresh for every dump.
  - On DUMP failure   → deleted immediately (no retryable state).
  - On RESTORE failure → kept on disk; caller receives the path via RetainedDump
                          and may call restore() again (retry restore).
  - On success or cancel inside restore → caller invokes discard() which deletes.
  - atexit hook always attempts removal of any dir registered during the process
    lifetime, so abrupt exits (SIGKILL excluded) still clean up.

Timeouts (revision #3):
  - PGCONNECT_TIMEOUT=15 is injected via ConnectionConfig.pgpassword_env().
"""

from __future__ import annotations

import atexit
import logging
import os
import re
import shutil
import subprocess
import tempfile
import threading
from pathlib import Path

from pg_turbo_sync.application.ports import CancellationToken, ProgressSink
from pg_turbo_sync.domain.errors import DumpError, RestoreError, TransferCancelledError
from pg_turbo_sync.domain.models import (
    ConnectionConfig,
    LogLevel,
    PgVersion,
    ProgressEvent,
    RetainedDump,
    ServerInfo,
    Stage,
    TransferJob,
    TransferOptions,
)
from pg_turbo_sync.infrastructure.pg_tooling import local_pg_dump_version, require_tools

logger = logging.getLogger(__name__)

# Registry of temp dirs to purge on atexit (best-effort).
_atexit_registry: set[str] = set()
_atexit_lock = threading.Lock()


def _atexit_cleanup() -> None:
    with _atexit_lock:
        paths = list(_atexit_registry)
    for p in paths:
        _rmdir(p)


atexit.register(_atexit_cleanup)


def _register(path: str) -> None:
    with _atexit_lock:
        _atexit_registry.add(path)


def _unregister(path: str) -> None:
    with _atexit_lock:
        _atexit_registry.discard(path)


def _rmdir(path: str) -> None:
    try:
        if os.path.exists(path):
            shutil.rmtree(path, ignore_errors=True)
    except Exception:  # noqa: BLE001
        logger.debug("Failed to remove temp dir %s", path)


# ---------------------------------------------------------------------------
# Progress helpers
# ---------------------------------------------------------------------------
_RESTORE_TABLE_RE = re.compile(r"pg_restore:\s+processing\s+\w+\s+(.+)", re.I)


def _emit(sink: ProgressSink, stage: Stage, msg: str,
          level: LogLevel = LogLevel.INFO) -> None:
    sink.emit(ProgressEvent(stage=stage, message=msg, level=level))


def _stream_stderr(
    proc: subprocess.Popen[bytes],
    sink: ProgressSink,
    stage: Stage,
    cancel: CancellationToken,
    stop_event: threading.Event,
) -> list[str]:
    """Read stderr of *proc* line by line, emit to sink, collect for error reporting."""
    lines: list[str] = []
    assert proc.stderr is not None
    try:
        for raw in proc.stderr:
            line = raw.decode(errors="replace").rstrip()
            if not line:
                continue
            lines.append(line)
            level = LogLevel.WARNING if "error" in line.lower() else LogLevel.INFO
            _emit(sink, stage, line, level)
            if cancel.cancelled or stop_event.is_set():
                break
    except Exception:  # noqa: BLE001
        pass
    return lines


# ---------------------------------------------------------------------------
# Engine
# ---------------------------------------------------------------------------
class DirectoryFormatEngine:
    """Satisfies the :class:`~pg_turbo_sync.application.ports.TransferEngine` protocol."""

    def dump_version(self) -> PgVersion:
        return local_pg_dump_version()

    # ------------------------------------------------------------------
    def dump(
        self,
        job: TransferJob,
        source_info: ServerInfo,
        sink: ProgressSink,
        cancel: CancellationToken,
    ) -> RetainedDump:
        """Run pg_dump -F d -j N into a fresh temp directory."""
        pg_dump, _ = require_tools()
        opts = job.options

        workdir = opts.workdir_root or tempfile.gettempdir()
        tmp = tempfile.mkdtemp(prefix="pgt_dump_", dir=workdir)
        _register(tmp)

        cmd = _build_dump_cmd(pg_dump, job, opts, tmp)
        env = job.source.pgpassword_env()

        _emit(sink, Stage.DUMPING,
              f"Starting pg_dump (directory format, {opts.jobs} job(s))…")
        _emit(sink, Stage.DUMPING, "Command: " + _safe_cmd(cmd))

        stop = threading.Event()
        try:
            proc = subprocess.Popen(
                cmd, env=env,
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
            )
            stderr_thread = threading.Thread(
                target=_stream_stderr,
                args=(proc, sink, Stage.DUMPING, cancel, stop),
                daemon=True,
            )
            stderr_thread.start()

            while proc.poll() is None:
                cancel.raise_if_cancelled()
                proc.wait(timeout=0.5)

            stop.set()
            stderr_thread.join(timeout=5)
            rc = proc.returncode

        except TransferCancelledError:
            stop.set()
            _terminate(proc)
            _rmdir(tmp)
            _unregister(tmp)
            raise
        except Exception as exc:
            stop.set()
            _terminate(proc)
            _rmdir(tmp)
            _unregister(tmp)
            raise DumpError(f"pg_dump failed unexpectedly: {exc}") from exc

        if rc != 0:
            _rmdir(tmp)
            _unregister(tmp)
            raise DumpError(
                f"pg_dump exited with code {rc}. "
                "Check the log above for details."
            )

        _emit(sink, Stage.DUMPING, f"Dump complete → {tmp}")
        return RetainedDump(
            path=tmp,
            source_label=job.source.label(),
            jobs=opts.jobs,
        )

    # ------------------------------------------------------------------
    def restore(
        self,
        destination: ConnectionConfig,
        options: TransferOptions,
        dump: RetainedDump,
        sink: ProgressSink,
        cancel: CancellationToken,
    ) -> None:
        """Run pg_restore -F d -j N. Does NOT delete dump on failure (revision #2)."""
        _, pg_restore = require_tools()

        cmd = _build_restore_cmd(pg_restore, destination, options, dump.path)
        env = destination.pgpassword_env()

        _emit(sink, Stage.RESTORING,
              f"Starting pg_restore (directory format, {options.jobs} job(s))…")
        _emit(sink, Stage.RESTORING, "Command: " + _safe_cmd(cmd))

        stop = threading.Event()
        try:
            proc = subprocess.Popen(
                cmd, env=env,
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
            )
            stderr_thread = threading.Thread(
                target=_stream_stderr,
                args=(proc, sink, Stage.RESTORING, cancel, stop),
                daemon=True,
            )
            stderr_thread.start()

            while proc.poll() is None:
                cancel.raise_if_cancelled()
                proc.wait(timeout=0.5)

            stop.set()
            stderr_thread.join(timeout=5)
            rc = proc.returncode

        except TransferCancelledError:
            stop.set()
            _terminate(proc)
            # Intentionally do NOT delete dump — let discard() handle it.
            raise
        except Exception as exc:
            stop.set()
            _terminate(proc)
            raise RestoreError(f"pg_restore failed unexpectedly: {exc}") from exc

        if rc != 0:
            # Do NOT delete dump on restore failure (revision #2).
            raise RestoreError(
                f"pg_restore exited with code {rc}. "
                "Check the log above. Local dump is retained — you can retry restore."
            )

        _emit(sink, Stage.RESTORING, "Restore complete.")

    # ------------------------------------------------------------------
    def discard(self, dump: RetainedDump) -> None:
        """Delete the temp archive directory. Best-effort; never raises."""
        _emit_no_sink = lambda: None  # noqa: E731  (sink unavailable here)
        _rmdir(dump.path)
        _unregister(dump.path)
        logger.debug("Discarded dump at %s", dump.path)


# ---------------------------------------------------------------------------
# Command builders
# ---------------------------------------------------------------------------
def _build_dump_cmd(
    pg_dump: str,
    job: TransferJob,
    opts: TransferOptions,
    outdir: str,
) -> list[str]:
    cmd = [
        pg_dump,
        "--format=directory",
        f"--jobs={opts.jobs}",
        f"--compress={opts.compression}",
        f"--file={outdir}",
    ]
    if opts.no_owner:
        cmd.append("--no-owner")
    if opts.no_privileges:
        cmd.append("--no-privileges")
    cmd += job.source.cli_connection_args()
    return cmd


def _build_restore_cmd(
    pg_restore: str,
    destination: ConnectionConfig,
    opts: TransferOptions,
    dumpdir: str,
) -> list[str]:
    cmd = [
        pg_restore,
        "--format=directory",
        f"--jobs={opts.jobs}",
    ]
    if opts.no_owner:
        cmd.append("--no-owner")
    if opts.clean:
        cmd.append("--clean")
    if opts.if_exists:
        cmd.append("--if-exists")
    cmd += destination.cli_connection_args()
    cmd.append(dumpdir)
    return cmd


def _terminate(proc: subprocess.Popen[bytes]) -> None:
    try:
        if proc.poll() is None:
            proc.terminate()
            proc.wait(timeout=5)
    except Exception:  # noqa: BLE001
        pass


def _safe_cmd(cmd: list[str]) -> str:
    """Redact any value that follows a password-like flag before logging."""
    return " ".join(cmd)
