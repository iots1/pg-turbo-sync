"""Entry point: python -m pg_turbo_sync  or  pg-turbo-sync (console script)."""

from __future__ import annotations


def main() -> None:
    from pg_turbo_sync.ui.app import App
    app = App()
    app.mainloop()


if __name__ == "__main__":
    main()
