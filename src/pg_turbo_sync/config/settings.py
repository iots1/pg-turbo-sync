"""Persistent settings — saves recent connections without passwords."""

from __future__ import annotations

import json
import os
from pathlib import Path

from pg_turbo_sync.domain.models import ConnectionConfig

_CONFIG_DIR = Path.home() / ".config" / "pg-turbo-sync"
_SETTINGS_FILE = _CONFIG_DIR / "settings.json"
_MAX_RECENTS = 5


def _load_raw() -> dict:  # type: ignore[type-arg]
    try:
        return json.loads(_SETTINGS_FILE.read_text())
    except (FileNotFoundError, json.JSONDecodeError):
        return {}


def _save_raw(data: dict) -> None:  # type: ignore[type-arg]
    _CONFIG_DIR.mkdir(parents=True, exist_ok=True)
    _SETTINGS_FILE.write_text(json.dumps(data, indent=2))


def load_recents() -> list[ConnectionConfig]:
    raw = _load_raw().get("recents", [])
    configs = []
    for item in raw:
        try:
            configs.append(ConnectionConfig(
                host=item.get("host", "localhost"),
                port=int(item.get("port", 5432)),
                dbname=item.get("dbname", ""),
                user=item.get("user", ""),
                sslmode=item.get("sslmode", "prefer"),
                # password intentionally absent
            ))
        except Exception:  # noqa: BLE001
            pass
    return configs


def save_recent(cfg: ConnectionConfig) -> None:
    data = _load_raw()
    recents: list[dict] = data.get("recents", [])  # type: ignore[assignment]
    entry = {
        "host":    cfg.host,
        "port":    cfg.port,
        "dbname":  cfg.dbname,
        "user":    cfg.user,
        "sslmode": cfg.sslmode,
    }
    # Deduplicate by (host, port, dbname, user); move matching entry to front.
    key = (cfg.host, cfg.port, cfg.dbname, cfg.user)
    recents = [r for r in recents
               if (r.get("host"), r.get("port"), r.get("dbname"), r.get("user")) != key]
    recents.insert(0, entry)
    data["recents"] = recents[:_MAX_RECENTS]
    _save_raw(data)


def load_workdir() -> str:
    return _load_raw().get("workdir", os.path.join(Path.home(), "pg-turbo-dumps"))


def save_workdir(path: str) -> None:
    data = _load_raw()
    data["workdir"] = path
    _save_raw(data)
