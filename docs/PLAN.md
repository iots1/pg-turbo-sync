# Plan: pg-turbo-sync — High-Performance PostgreSQL DB Transfer Desktop App

## Context
The repo is an empty git project. The goal is a **desktop application** that copies an entire
PostgreSQL database from a **source ("target")** server to a **destination** server using the
native `pg_dump` / `pg_restore` tooling, driven by a clean **CustomTkinter** UI.

Decisions confirmed with the user:
- **License:** MIT (open source).
- **Engine:** **Directory-format dump + parallel restore.** `pg_restore -j` cannot read a
  parallel stream from stdin, so we **do not** pipe-stream. Instead `pg_dump -F d -j N` writes a
  directory-format archive into a managed temp dir, then `pg_restore -j N -d <dst>` loads it in
  parallel. The temp dir is cleaned up **foolproof** via `try/finally` **and** an `atexit` hook.
- **Pre-flight version check:** before transferring, verify the local `pg_dump` major version is
  **>=** the source server's major version (older `pg_dump` cannot dump a newer server).
- **Transform:** Faithful **migrate-as-is** copy (schema + data), optimized via parallelism and
  compression. No row/column mutation in v1 (architecture leaves room to add it later).
- **Runtime:** Python 3.12 in a **venv**. Environment confirmed: `Python 3.12.12`,
  `pg_dump 18.3` present on PATH.

The app must be high-performance, minimal/clean UI/UX, follow clean architecture, ship unit
tests, a Makefile (run / test / hot-reload), and docs (README, CLAUDE, CODE_OF_CONDUCT, LICENSE).

---

## Architecture (Clean Architecture, dependency rule points inward)

```
pg-turbo-sync/
├── src/pg_turbo_sync/
│   ├── __init__.py
│   ├── __main__.py                  # `python -m pg_turbo_sync` entrypoint
│   ├── domain/                      # Pure business types — ZERO external deps
│   │   ├── models.py                # ConnectionConfig, TransferOptions, TransferJob,
│   │   │                            #   ProgressEvent, TransferResult, JobStatus(enum)
│   │   └── errors.py                # ConnectionError, DumpError, RestoreError, ToolNotFound
│   ├── application/                 # Use cases — depends only on domain + ports
│   │   ├── ports.py                 # Protocols: TransferEnginePort, ConnectionTesterPort,
│   │   │                            #   ProgressSink
│   │   └── transfer_service.py      # Orchestrates: validate → test conns → run transfer,
│   │                                #   emits ProgressEvents, returns TransferResult
│   ├── infrastructure/              # Concrete adapters (subprocess, psycopg)
│   │   ├── pg_tooling.py            # locate pg_dump/pg_restore, version check, dsn builder
│   │   ├── streaming_engine.py     # TransferEnginePort impl: pipe pg_dump|pg_restore,
│   │   │                            #   parallel jobs, line-parse progress, PGPASSWORD via env
│   │   └── connection_tester.py    # ConnectionTesterPort impl (psycopg quick SELECT 1)
│   ├── ui/                          # CustomTkinter — depends on application only
│   │   ├── app.py                   # CTk root, theme, window, view router
│   │   ├── theme.py                 # color tokens, fonts, spacing (minimal design system)
│   │   ├── controller.py            # bridges UI <-> TransferService on a worker thread,
│   │   │                            #   marshals ProgressEvents back via queue + .after()
│   │   ├── views/
│   │   │   ├── connection_form.py   # source + destination cards (host/port/db/user/pass/ssl)
│   │   │   └── transfer_view.py     # progress bar, live log, start/cancel, summary
│   │   └── widgets/
│   │       ├── connection_card.py   # reusable labeled connection input group
│   │       └── log_console.py       # autoscrolling read-only log textbox
│   └── config/
│       └── settings.py              # load/save recent connections (JSON, no secrets stored)
├── tests/
│   ├── unit/
│   │   ├── test_models.py
│   │   ├── test_transfer_service.py # fakes for engine + tester (no real DB)
│   │   ├── test_pg_tooling.py       # dsn building, tool discovery (monkeypatch shutil.which)
│   │   └── test_streaming_engine.py # subprocess mocked; verify arg construction & progress parse
│   └── conftest.py                  # shared fakes/fixtures
├── assets/                          # icons (optional)
├── pyproject.toml                   # build (hatchling), deps, ruff, pytest, mypy config
├── Makefile
├── README.md
├── CLAUDE.md
├── CODE_OF_CONDUCT.md
├── LICENSE                          # MIT (standard filename; README links it)
├── .gitignore
└── .env.example                     # optional default connection values for dev
```

**Dependency rule:** `ui → application → domain`; `infrastructure → application(ports)+domain`.
The UI never imports `subprocess`/`psycopg`; it only talks to `TransferService` through ports,
so the engine can be faked in tests and swapped later.

---

## Key design details

### Performance (the core ask)
- **Directory-format, both sides parallel:**
  `pg_dump -F d -j N -Z <level> --no-owner --no-privileges -f <tmp> <src_dsn>` then
  `pg_restore -F d -j N -d <dst_dsn> --no-owner --clean --if-exists <tmp>`.
  Directory format is the only format that supports parallel dump **and** parallel restore.
- **Managed temp dir:** created under the OS temp root (or a user-chosen path); removed in a
  `finally` block and also registered with `atexit` so an abrupt exit still cleans up.
- **Pre-flight version check:** compare `pg_dump --version` major vs source `server_version_num`;
  abort early with a clear `VersionMismatchError` if `pg_dump` is older than the server.
- **Parallel jobs `-j`:** default to `os.cpu_count()`, user-adjustable in UI (1–N).
- **Compression `-Z`:** light default (e.g. 3) to shrink on-disk archive without burning CPU.
- **Non-blocking UI:** transfer runs on a `threading.Thread`; progress flows back through a
  `queue.Queue` drained by `root.after(100, ...)` — UI thread never blocks, no freezes.
- **Streaming log parse:** read `pg_restore` stderr line-by-line to surface progress/errors live.
- **Cancellation:** terminate the process group cleanly on Cancel.

### Security
- Passwords passed via `PGPASSWORD` in the child process env (never on argv, never logged).
- `settings.py` persists only host/port/db/user of recent connections — **never passwords**.

### UI/UX (minimal style)
- Single window, two states: **Connection** screen → **Transfer** screen.
- `theme.py` holds a small token set (bg, surface, accent, text, danger; one font family; 8px
  spacing grid). Dark mode default, light toggle. Generous whitespace, flat cards, one accent
  color, clear primary action button.

---

## Tooling / config files

**pyproject.toml** — `src/` layout, hatchling backend, Python `>=3.12`.
- Runtime deps: `customtkinter`, `psycopg[binary]`.
- Dev deps: `pytest`, `pytest-cov`, `ruff`, `mypy`, `watchdog` (hot reload).
- Console script: `pg-turbo-sync = "pg_turbo_sync.__main__:main"`.
- Tool config blocks for ruff, mypy, pytest (coverage on `src/`).

**Makefile** targets:
- `make venv` — create `.venv` with `python3.12 -m venv`.
- `make install` — `pip install -e ".[dev]"`.
- `make run` — launch the app (`python -m pg_turbo_sync`).
- `make dev` / `make watch` — hot reload via `watchdog` (`watchmedo auto-restart` on `src/`).
- `make test` — `pytest` with coverage.
- `make lint` / `make format` — ruff check / format.
- `make typecheck` — mypy.
- `make clean` — remove caches/build artifacts.
- `.PHONY` declared; targets assume `.venv` and use `$(VENV)/bin/...`.

**Docs:**
- `README.md` — overview, screenshots placeholder, prerequisites (Postgres client tools on PATH),
  install/run via Makefile, performance notes, architecture diagram, license badge.
- `CLAUDE.md` — project map, architecture rules (dependency direction), how to run/test/hot-reload,
  conventions (ports/adapters, no subprocess in UI, secrets handling), common tasks.
- `CODE_OF_CONDUCT.md` — Contributor Covenant v2.1, contact `iotechsoft@gmail.com`.
- `LICENSE` — MIT, current year, author from git/email.

---

## Implementation Checklist

### Foundations
- [x] `pyproject.toml` — hatchling/src-layout, deps, ruff/mypy/pytest config
- [x] `Makefile` — venv, install, run, dev (hot-reload), test, lint, format, typecheck, check, clean
- [x] `.gitignore`, `.env.example`

### Domain layer (`src/pg_turbo_sync/domain/`)
- [x] `errors.py` — `PgTurboSyncError`, `ToolNotFoundError`, `VersionMismatchError`, `ConnectionTestError`, `DumpError`, `RestoreError`, `TransferCancelledError`
- [x] `models.py` — `PgVersion`, `ServerInfo`, `ConnectionConfig` (password via PGPASSWORD, never argv), `TransferOptions`, `TransferJob`, `RetainedDump`, `ProgressEvent`, `TransferResult` + `JobStatus`/`Stage`/`LogLevel` enums; `TEST_CONNECT_TIMEOUT=5`, `SUBPROCESS_CONNECT_TIMEOUT=15`

### Application layer (`src/pg_turbo_sync/application/`)
- [x] `ports.py` — `ProgressSink`, `CancellationToken`, `ConnectionTester`, `TransferEngine` (split into `dump`/`restore`/`discard` for phase recovery)
- [x] `transfer_service.py` — `TransferService.run()` + `retry_restore()`; `ThreadCancellationToken`; phase-recovery logic (dump kept on `RESTORE_FAILED`, discarded only on success/cancel)

### Infrastructure layer (`src/pg_turbo_sync/infrastructure/`)
- [x] `pg_tooling.py` — `find_tool`, `local_pg_dump_version` (cached, version regex), `require_tools`
- [x] `connection_tester.py` — `PsycopgConnectionTester` with 5 s `connect_timeout`; reads `server_version_num`
- [x] `streaming_engine.py` — `DirectoryFormatEngine`: `pg_dump -F d -j N`, `pg_restore -F d -j N`; temp-dir atexit registry; stderr→ProgressEvent streaming; cancel via `proc.terminate()`; **restore failure does NOT delete dump**

### UI layer (`src/pg_turbo_sync/ui/`)
- [x] `theme.py` — design tokens (dark palette, 8-pt grid, one accent)
- [x] `widgets/log_console.py` — auto-scrolling CTkTextbox with INFO/WARNING/ERROR colours
- [x] `widgets/connection_card.py` — labeled input group (host/port/db/user/password/sslmode)
- [x] `views/connection_form.py` — source + destination cards, options row (jobs/compression/workdir), Start button
- [x] `views/transfer_view.py` — progress bar, live log, stage label, Cancel / Retry Restore / Back buttons; handles `RESTORE_FAILED` → enables Retry
- [x] `controller.py` — `TransferController`: worker thread + `queue.Queue` + `root.after(100)` drain; `start()` + `retry_restore()`
- [x] `app.py` — `App(CTk)`: wires infra→application→UI; routes Connection ↔ Transfer screens
- [x] `__main__.py` — `main()` entry point

### Config
- [x] `config/settings.py` — load/save recent connections (no passwords) + workdir

### Tests (`tests/`)
- [x] `conftest.py` — `FakeConnectionTester`, `FakeTransferEngine`, `CaptureSink`, `_make_job_like`, `make_config`, `make_dump`, `make_server_info`
- [x] `unit/test_models.py` — 16 tests (PgVersion, ConnectionConfig, TransferOptions, TransferResult)
- [x] `unit/test_pg_tooling.py` — 6 tests (binary discovery, version parse, timeout, cache)
- [x] `unit/test_transfer_service.py` — 14 tests (happy path, preflight, connection failures, phase recovery, cancellation)
- [x] `unit/test_streaming_engine.py` — 13 tests (command builders, dump/restore subprocess mock, restore-failure preserves dump dir)

**Total: 49 tests, 49 passing** (`pytest tests/unit/ --no-cov`)

### Documentation
- [x] `README.md`
- [x] `CLAUDE.md`
- [x] `CODE_OF_CONDUCT.md`
- [x] `LICENSE` (MIT 2026)
- [x] `docs/PLAN.md` (this file)

---

## Verification
- [x] `make venv && make install` — installs cleanly on Python 3.12
- [x] `pytest tests/unit/ --no-cov` — 49/49 green, no DB or pg_dump invoked
- [ ] `make lint && make typecheck` — pending (run after install)
- [ ] `make run` — UI launch (requires display; test manually)
- [ ] **Live smoke** — two reachable PG servers: fill both cards, Start, confirm progress streams and destination is populated; cancel mid-run terminates cleanly; simulate restore failure and confirm "Retry Restore" button activates
