"""ConnectionForm — the first screen: source + destination cards + options."""

from __future__ import annotations

import os
from typing import Callable

import customtkinter as ctk

from pg_turbo_sync.config import settings
from pg_turbo_sync.domain.models import ConnectionConfig, TransferJob, TransferOptions
from pg_turbo_sync.ui.theme import T
from pg_turbo_sync.ui.widgets.connection_card import ConnectionCard


class ConnectionForm(ctk.CTkFrame):
    """Fills the full window; calls ``on_start(job)`` when the user clicks Start."""

    def __init__(
        self,
        master: ctk.CTkBaseClass,
        on_start: Callable[[TransferJob], None],
        **kwargs: object,
    ) -> None:
        super().__init__(master, fg_color=T.BG, **kwargs)  # type: ignore[arg-type]
        self._on_start = on_start
        self._build()
        self._restore_recents()

    # ------------------------------------------------------------------
    def _build(self) -> None:
        self.grid_columnconfigure((0, 1), weight=1)
        self.grid_rowconfigure(1, weight=1)

        # Header
        ctk.CTkLabel(
            self, text="pg-turbo-sync", font=(T.FONT_FAMILY, 22, "bold"),
            text_color=T.TEXT,
        ).grid(row=0, column=0, columnspan=2, pady=(T.PAD_LG, T.PAD_SM))

        # Connection cards
        self._src_card = ConnectionCard(self, title="Source Database")
        self._src_card.grid(row=1, column=0, padx=(T.PAD_LG, T.PAD_SM),
                            pady=T.PAD_SM, sticky="nsew")

        self._dst_card = ConnectionCard(self, title="Destination Database")
        self._dst_card.grid(row=1, column=1, padx=(T.PAD_SM, T.PAD_LG),
                            pady=T.PAD_SM, sticky="nsew")

        # Options row
        opts = ctk.CTkFrame(self, fg_color="transparent")
        opts.grid(row=2, column=0, columnspan=2, padx=T.PAD_LG, pady=T.PAD_SM, sticky="ew")
        opts.grid_columnconfigure((0, 1, 2, 3, 4), weight=1)

        ctk.CTkLabel(opts, text="Parallel jobs", font=T.FONT_BODY,
                     text_color=T.TEXT_DIM).grid(row=0, column=0, sticky="e", padx=(0, 4))
        self._jobs_var = ctk.StringVar(value=str(os.cpu_count() or 4))
        ctk.CTkEntry(opts, textvariable=self._jobs_var, width=60,
                     font=T.FONT_BODY, fg_color=T.SURFACE_2,
                     border_color=T.BORDER, text_color=T.TEXT,
                     corner_radius=6).grid(row=0, column=1, sticky="w", padx=(0, T.PAD))

        ctk.CTkLabel(opts, text="Compression (0–9)", font=T.FONT_BODY,
                     text_color=T.TEXT_DIM).grid(row=0, column=2, sticky="e", padx=(0, 4))
        self._compress_var = ctk.StringVar(value="3")
        ctk.CTkEntry(opts, textvariable=self._compress_var, width=60,
                     font=T.FONT_BODY, fg_color=T.SURFACE_2,
                     border_color=T.BORDER, text_color=T.TEXT,
                     corner_radius=6).grid(row=0, column=3, sticky="w", padx=(0, T.PAD))

        ctk.CTkLabel(opts, text="Work dir", font=T.FONT_BODY,
                     text_color=T.TEXT_DIM).grid(row=0, column=4, sticky="e", padx=(0, 4))

        workdir_frame = ctk.CTkFrame(opts, fg_color="transparent")
        workdir_frame.grid(row=0, column=5, sticky="ew", columnspan=2)
        self._workdir_var = ctk.StringVar(value=settings.load_workdir())
        ctk.CTkEntry(workdir_frame, textvariable=self._workdir_var, width=200,
                     font=T.FONT_BODY, fg_color=T.SURFACE_2,
                     border_color=T.BORDER, text_color=T.TEXT,
                     corner_radius=6).pack(side="left", padx=(0, 4))
        ctk.CTkButton(workdir_frame, text="Browse", width=70,
                      font=T.FONT_SMALL,
                      fg_color=T.SURFACE_2, hover_color=T.BORDER,
                      text_color=T.TEXT, corner_radius=6,
                      command=self._browse_workdir).pack(side="left")

        # Error label
        self._error_var = ctk.StringVar()
        self._error_label = ctk.CTkLabel(
            self, textvariable=self._error_var, font=T.FONT_SMALL,
            text_color=T.DANGER,
        )
        self._error_label.grid(row=3, column=0, columnspan=2, pady=(0, T.PAD_SM))

        # Start button
        self._start_btn = ctk.CTkButton(
            self, text="Start Transfer", font=(T.FONT_FAMILY, 14, "bold"),
            fg_color=T.ACCENT, hover_color=T.ACCENT_HOVER,
            text_color="#ffffff", corner_radius=T.RADIUS, height=44,
            command=self._on_click_start,
        )
        self._start_btn.grid(row=4, column=0, columnspan=2,
                             padx=T.PAD_LG, pady=(0, T.PAD_LG), sticky="ew")

    # ------------------------------------------------------------------
    def _on_click_start(self) -> None:
        self._error_var.set("")
        try:
            src = self._src_card.get_config()
            dst = self._dst_card.get_config()
        except Exception as exc:
            self._error_var.set(str(exc))
            return

        err = _validate_config(src, "Source") or _validate_config(dst, "Destination")
        if err:
            self._error_var.set(err)
            return

        try:
            jobs = int(self._jobs_var.get())
            compression = int(self._compress_var.get())
        except ValueError:
            self._error_var.set("Jobs and Compression must be integers.")
            return

        workdir = self._workdir_var.get().strip() or None
        if workdir:
            settings.save_workdir(workdir)

        settings.save_recent(src)
        settings.save_recent(dst)

        job = TransferJob(
            source=src,
            destination=dst,
            options=TransferOptions(
                jobs=jobs,
                compression=compression,
                workdir_root=workdir,
            ),
        )
        self._on_start(job)

    def _browse_workdir(self) -> None:
        from tkinter import filedialog
        path = filedialog.askdirectory(title="Select work directory for dump files")
        if path:
            self._workdir_var.set(path)

    def _restore_recents(self) -> None:
        recents = settings.load_recents()
        if len(recents) >= 1:
            self._src_card.set_config(recents[0])
        if len(recents) >= 2:
            self._dst_card.set_config(recents[1])

    def show_error(self, message: str) -> None:
        self._error_var.set(message)

    def set_enabled(self, enabled: bool) -> None:
        self._src_card.set_enabled(enabled)
        self._dst_card.set_enabled(enabled)
        self._start_btn.configure(state="normal" if enabled else "disabled")


def _validate_config(cfg: ConnectionConfig, label: str) -> str | None:
    if not cfg.dbname:
        return f"{label}: database name is required."
    if not cfg.user:
        return f"{label}: user is required."
    return None
