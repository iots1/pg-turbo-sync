"""Unit tests — pg_tooling (binary discovery, version parsing)."""

from __future__ import annotations

import subprocess
from unittest.mock import MagicMock, patch

import pytest

from pg_turbo_sync.domain.errors import ToolNotFoundError
from pg_turbo_sync.domain.models import PgVersion
from pg_turbo_sync.infrastructure import pg_tooling


class TestFindTool:
    def test_raises_when_missing(self):
        with patch("shutil.which", return_value=None):
            with pytest.raises(ToolNotFoundError, match="not found"):
                pg_tooling.find_tool("pg_dump")

    def test_returns_path_when_found(self):
        with patch("shutil.which", return_value="/usr/bin/pg_dump"):
            assert pg_tooling.find_tool("pg_dump") == "/usr/bin/pg_dump"


class TestLocalPgDumpVersion:
    def _mock_version(self, output: str):
        # Clear the lru_cache so each test gets a fresh call.
        pg_tooling.local_pg_dump_version.cache_clear()
        with patch("shutil.which", return_value="/usr/bin/pg_dump"):
            with patch("subprocess.check_output", return_value=output):
                return pg_tooling.local_pg_dump_version()

    def test_parses_major_minor(self):
        ver = self._mock_version("pg_dump (PostgreSQL) 18.3\n")
        assert ver == PgVersion(18, 3)

    def test_parses_older_format(self):
        ver = self._mock_version("pg_dump (PostgreSQL) 14.0\n")
        assert ver.major == 14

    def test_raises_on_unparseable_output(self):
        pg_tooling.local_pg_dump_version.cache_clear()
        with patch("shutil.which", return_value="/usr/bin/pg_dump"):
            with patch("subprocess.check_output", return_value="garbage output"):
                with pytest.raises(ToolNotFoundError):
                    pg_tooling.local_pg_dump_version()

    def test_raises_on_timeout(self):
        pg_tooling.local_pg_dump_version.cache_clear()
        with patch("shutil.which", return_value="/usr/bin/pg_dump"):
            with patch("subprocess.check_output",
                       side_effect=subprocess.TimeoutExpired("pg_dump", 10)):
                with pytest.raises(ToolNotFoundError, match="timed out"):
                    pg_tooling.local_pg_dump_version()

    def teardown_method(self, _):
        pg_tooling.local_pg_dump_version.cache_clear()
