# CLAUDE.md — pg-turbo-sync

## Quick start

```bash
make venv && make install   # one-time setup
make run                    # launch app
make dev                    # hot-reload
make test                   # unit tests (no DB needed)
make check                  # lint + typecheck + tests
```

## Architecture (dependency rule points inward)

```
domain/          zero external deps — pure models, enums, errors
application/     depends only on domain + ports.py (Protocols)
infrastructure/  depends on application/ports + domain; owns subprocess + psycopg
ui/              depends on application only — never imports subprocess/psycopg
config/          JSON persistence — no secrets
```

Never import `subprocess`, `psycopg`, or `customtkinter` from `domain/` or `application/`.

## Key files

| File | What it does |
|------|-------------|
| `domain/models.py` | `ConnectionConfig`, `TransferOptions`, `RetainedDump`, `TransferResult`, `PgVersion` |
| `domain/errors.py` | Error hierarchy — catch `PgTurboSyncError` in the UI |
| `application/ports.py` | `TransferEngine` (dump/restore/discard), `ConnectionTester`, `ProgressSink` Protocols |
| `application/transfer_service.py` | Orchestrates flow; exposes `run()` and `retry_restore()` |
| `infrastructure/streaming_engine.py` | `DirectoryFormatEngine` — pg_dump -F d + pg_restore -F d, atexit cleanup |
| `infrastructure/connection_tester.py` | psycopg3, 5 s connect timeout |
| `infrastructure/pg_tooling.py` | Binary discovery, version parsing (cached) |
| `ui/controller.py` | Worker thread + queue.Queue + root.after() drain |
| `ui/app.py` | CTk root, wires infra → application → UI |

## Phase recovery (revision #2)

If `pg_restore` fails, `TransferResult.status == RESTORE_FAILED` and `.retained_dump` holds the on-disk archive path. Call `service.retry_restore(job, dump, sink, cancel)` to re-run only the restore. Discard the archive only on success or explicit cancel — never on restore failure.

## Secrets handling

- Passwords via `PGPASSWORD` env var (see `ConnectionConfig.pgpassword_env()`).
- `PGCONNECT_TIMEOUT=15` injected into every subprocess env.
- `config/settings.py` persists host/port/dbname/user only — never password.

## Adding a new infrastructure adapter

1. Create `infrastructure/my_adapter.py` satisfying the relevant Protocol in `ports.py`.
2. Wire it in `ui/app.py` where `DirectoryFormatEngine` / `PsycopgConnectionTester` are instantiated.
3. Add unit tests with fakes in `tests/unit/`.

## Running tests without a database

All unit tests use `FakeConnectionTester` and `FakeTransferEngine` (in `tests/conftest.py`). No live DB or `pg_dump` binary is invoked; subprocess calls are patched via `unittest.mock`.
