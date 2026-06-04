"""PsycopgConnectionTester — verifies a connection and reads server_version_num.

Uses psycopg 3's synchronous API with a hard connect_timeout so a dead host
fails in ≤5 s instead of blocking the worker thread (revision #3).
"""

from __future__ import annotations

import psycopg

from pg_turbo_sync.domain.errors import ConnectionTestError
from pg_turbo_sync.domain.models import (
    TEST_CONNECT_TIMEOUT,
    ConnectionConfig,
    PgVersion,
    ServerInfo,
)


class PsycopgConnectionTester:
    """Satisfies the :class:`~pg_turbo_sync.application.ports.ConnectionTester` protocol."""

    def fetch_server_info(self, config: ConnectionConfig) -> ServerInfo:
        """Open a short-lived connection and read ``server_version_num``.

        Raises :class:`ConnectionTestError` on any failure.
        """
        kw = config.libpq_keywords()
        kw["connect_timeout"] = str(TEST_CONNECT_TIMEOUT)
        # libpq keyword for sslmode travels through connect_kwargs, not the
        # conninfo string, so sslmode is already in kw via libpq_keywords().

        try:
            with psycopg.connect(**kw, autocommit=True) as conn:  # type: ignore[call-overload]
                row = conn.execute("SELECT current_setting('server_version_num')").fetchone()
        except psycopg.OperationalError as exc:
            raise ConnectionTestError(
                f"Cannot connect to {config.label()}: {exc}"
            ) from exc
        except Exception as exc:
            raise ConnectionTestError(
                f"Unexpected error connecting to {config.label()}: {exc}"
            ) from exc

        if row is None:
            raise ConnectionTestError(
                f"server_version_num query returned no rows for {config.label()}"
            )

        raw = str(row[0])  # e.g. "180003"
        version_num = int(raw)
        major = version_num // 10000
        minor = (version_num % 10000) // 100

        return ServerInfo(version=PgVersion(major, minor), raw_version=raw)
