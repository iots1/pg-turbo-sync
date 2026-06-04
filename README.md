# pg-turbo-sync

> High-performance PostgreSQL database transfer desktop app — powered by `pg_dump` directory-format with parallel jobs and a minimal CustomTkinter UI.

[![License: MIT](https://img.shields.io/badge/License-MIT-blue.svg)](LICENSE)
[![Python 3.12+](https://img.shields.io/badge/python-3.12%2B-blue)](https://www.python.org)

---

## Features

- **Parallel dump + restore** — uses `pg_dump -F d -j N` + `pg_restore -j N` (directory format is the only format that supports both sides in parallel)
- **Phase recovery** — if the restore step fails (e.g. network drop), the local dump is kept on disk so you can retry without re-downloading from the source
- **Pre-flight version check** — local `pg_dump` must be ≥ source server major version; aborts early with a clear error otherwise
- **Non-blocking UI** — all I/O on a background thread; progress streamed to UI via a thread-safe queue
- **Secure by design** — passwords travel via `PGPASSWORD` env var, never on argv; never persisted to disk
- **Minimal dark UI** — CustomTkinter, 8-pt grid, single accent colour

---

## Prerequisites

### 1. Python 3.12

| Platform | Command |
|----------|---------|
| macOS (Homebrew) | `brew install python@3.12` |
| Ubuntu / Debian | `sudo apt install python3.12 python3.12-venv` |
| Windows | Download from [python.org](https://www.python.org/downloads/) |

### 2. Tkinter (required by CustomTkinter)

Homebrew Python does **not** bundle Tkinter — install it separately:

| Platform | Command |
|----------|---------|
| macOS (Homebrew) | `brew install python-tk@3.12` |
| Ubuntu / Debian | `sudo apt install python3-tk` |
| Fedora / RHEL | `sudo dnf install python3-tkinter` |
| Windows | Tkinter is included in the official Python installer (tick "tcl/tk" during setup) |

Verify:
```bash
python3.12 -c "import tkinter; tkinter._test()"
# should open a small test window
```

### 3. PostgreSQL client tools (`pg_dump` + `pg_restore`)

The tools must be on your `PATH` and their **major version must be ≥ the source server**.

| Platform | Command |
|----------|---------|
| macOS (Homebrew) | `brew install libpq` then `brew link --force libpq` |
| macOS (full PG) | `brew install postgresql@17` then add to PATH |
| Ubuntu / Debian | `sudo apt install postgresql-client` |
| Fedora / RHEL | `sudo dnf install postgresql` |
| Windows | Install [PostgreSQL](https://www.postgresql.org/download/windows/) and add `bin/` to PATH |

Verify:
```bash
pg_dump --version    # e.g. pg_dump (PostgreSQL) 17.x
pg_restore --version
```

> **macOS tip:** if you installed via `libpq`, add to your shell profile:
> ```bash
> export PATH="/opt/homebrew/opt/libpq/bin:$PATH"
> ```

---

## Quick Start

```bash
git clone https://github.com/iotechsoft/pg-turbo-sync
cd pg-turbo-sync

make install    # creates .venv and installs all dependencies
make run        # launch the desktop app
```

> First run only — `make install` creates the `.venv` automatically via `make venv`.

---

## Development

```bash
make dev        # hot-reload — restarts app on every src/ file save
make test       # pytest + coverage (no real DB needed — all infra is mocked)
make lint       # ruff check
make format     # ruff format + auto-fix
make typecheck  # mypy --strict
make check      # lint + typecheck + test in one shot
make clean      # remove build artefacts and caches
```

---

## Usage

1. **Fill in source** — host, port, database, user, password, SSL mode
2. **Fill in destination** — same fields for the target server
3. Tune **Parallel jobs** (default: CPU count) and **Compression** (0–9, default 3)
4. Choose a **Work dir** — where the temporary dump directory is created (needs free disk space ≈ compressed DB size)
5. Click **Start Transfer**
6. If the restore step fails, click **Retry Restore** to re-run it from the local dump without repeating the dump phase

---

## Architecture

```
domain/          ← pure value objects, enums, errors (no external deps)
application/     ← TransferService use case + Protocol ports
infrastructure/  ← pg_tooling, DirectoryFormatEngine, PsycopgConnectionTester
ui/              ← CustomTkinter app, controller (queue bridge), views, widgets
config/          ← JSON settings (recents, workdir — no passwords)
```

Dependency rule: `ui → application → domain` ; `infrastructure → application(ports) + domain`.

---

## Performance Notes

Directory format (`-F d`) is the only `pg_dump` format that supports `-j` parallel workers on **both** the dump and restore sides. On a 4-core machine, a 10 GB database typically completes 2–4× faster than a single-threaded run. Tune **Parallel jobs** and **Compression** in the UI to balance speed vs. disk usage.

---

## License

[MIT](LICENSE) © 2026 iotechsoft
