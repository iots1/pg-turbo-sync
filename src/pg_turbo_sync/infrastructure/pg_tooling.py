"""pg_tooling — discover pg_dump/pg_restore binaries and parse their versions."""

from __future__ import annotations

import re
import shutil
import subprocess
from functools import cache

from pg_turbo_sync.domain.errors import ToolNotFoundError
from pg_turbo_sync.domain.models import PgVersion


_VERSION_RE = re.compile(r"pg_(?:dump|restore)\s+\(PostgreSQL\)\s+(\d+)\.(\d+)", re.I)


def find_tool(name: str) -> str:
    """Return the full path to *name* (``pg_dump`` or ``pg_restore``).

    Raises :class:`ToolNotFoundError` when the binary is not on PATH.
    """
    path = shutil.which(name)
    if path is None:
        raise ToolNotFoundError(
            f"'{name}' was not found on PATH. "
            "Install PostgreSQL client tools and make sure they are on your PATH."
        )
    return path


@cache
def local_pg_dump_version() -> PgVersion:
    """Return the major/minor version of the local pg_dump binary.

    Result is cached so the subprocess is only spawned once per process.
    Raises :class:`ToolNotFoundError` if the binary is missing.
    """
    path = find_tool("pg_dump")
    try:
        out = subprocess.check_output([path, "--version"], text=True, timeout=10)
    except subprocess.TimeoutExpired as exc:
        raise ToolNotFoundError("'pg_dump --version' timed out.") from exc
    except OSError as exc:
        raise ToolNotFoundError(f"Failed to run pg_dump: {exc}") from exc

    m = _VERSION_RE.search(out)
    if not m:
        raise ToolNotFoundError(f"Cannot parse pg_dump version from: {out!r}")
    return PgVersion(int(m.group(1)), int(m.group(2)))


def require_tools() -> tuple[str, str]:
    """Ensure both ``pg_dump`` and ``pg_restore`` are present.

    Returns ``(pg_dump_path, pg_restore_path)``. Raises :class:`ToolNotFoundError`
    on the first missing binary.
    """
    return find_tool("pg_dump"), find_tool("pg_restore")
