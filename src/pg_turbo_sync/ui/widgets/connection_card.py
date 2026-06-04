"""ConnectionCard — reusable labeled form group for one database connection."""

from __future__ import annotations

import customtkinter as ctk

from pg_turbo_sync.domain.models import ConnectionConfig
from pg_turbo_sync.ui.theme import T


class ConnectionCard(ctk.CTkFrame):
    """A flat card containing all fields for one PostgreSQL connection."""

    def __init__(self, master: ctk.CTkBaseClass, title: str, **kwargs: object) -> None:
        super().__init__(
            master,
            fg_color=T.SURFACE,
            corner_radius=T.RADIUS,
            border_width=1,
            border_color=T.BORDER,
            **kwargs,  # type: ignore[arg-type]
        )
        self._build(title)

    def _build(self, title: str) -> None:
        p = T.PAD
        self.grid_columnconfigure(1, weight=1)

        ctk.CTkLabel(self, text=title, font=T.FONT_TITLE, text_color=T.TEXT).grid(
            row=0, column=0, columnspan=2, sticky="w", padx=p, pady=(p, T.PAD_SM)
        )

        fields: list[tuple[str, str, bool]] = [
            ("Host",     "localhost", False),
            ("Port",     "5432",      False),
            ("Database", "",          False),
            ("User",     "",          False),
            ("Password", "",          True),
        ]
        self._entries: dict[str, ctk.CTkEntry] = {}
        for i, (label, placeholder, secret) in enumerate(fields, start=1):
            ctk.CTkLabel(self, text=label, font=T.FONT_BODY, text_color=T.TEXT_DIM).grid(
                row=i, column=0, sticky="e", padx=(p, T.PAD_SM), pady=4
            )
            entry = ctk.CTkEntry(
                self,
                placeholder_text=placeholder,
                font=T.FONT_BODY,
                fg_color=T.SURFACE_2,
                border_color=T.BORDER,
                text_color=T.TEXT,
                show="•" if secret else "",
                corner_radius=6,
            )
            entry.grid(row=i, column=1, sticky="ew", padx=(0, p), pady=4)
            self._entries[label.lower()] = entry

        # SSL mode dropdown
        ctk.CTkLabel(self, text="SSL mode", font=T.FONT_BODY, text_color=T.TEXT_DIM).grid(
            row=len(fields) + 1, column=0, sticky="e", padx=(p, T.PAD_SM), pady=(4, p)
        )
        self._ssl_var = ctk.StringVar(value="prefer")
        ctk.CTkOptionMenu(
            self,
            values=["disable", "allow", "prefer", "require", "verify-ca", "verify-full"],
            variable=self._ssl_var,
            font=T.FONT_BODY,
            fg_color=T.SURFACE_2,
            button_color=T.ACCENT,
            button_hover_color=T.ACCENT_HOVER,
            text_color=T.TEXT,
            corner_radius=6,
        ).grid(row=len(fields) + 1, column=1, sticky="ew", padx=(0, p), pady=(4, p))

    # ------------------------------------------------------------------
    def get_config(self) -> ConnectionConfig:
        def _val(key: str) -> str:
            return self._entries[key].get().strip()

        port_str = _val("port") or "5432"
        try:
            port = int(port_str)
        except ValueError:
            port = 5432

        return ConnectionConfig(
            host=_val("host") or "localhost",
            port=port,
            dbname=_val("database"),
            user=_val("user"),
            password=self._entries["password"].get(),
            sslmode=self._ssl_var.get(),
        )

    def set_config(self, cfg: ConnectionConfig) -> None:
        mapping = {
            "host":     str(cfg.host),
            "port":     str(cfg.port),
            "database": cfg.dbname,
            "user":     cfg.user,
        }
        for key, val in mapping.items():
            e = self._entries[key]
            e.delete(0, "end")
            e.insert(0, val)
        self._ssl_var.set(cfg.sslmode)
        # Never pre-fill the password field from config.

    def set_enabled(self, enabled: bool) -> None:
        state = "normal" if enabled else "disabled"
        for e in self._entries.values():
            e.configure(state=state)
