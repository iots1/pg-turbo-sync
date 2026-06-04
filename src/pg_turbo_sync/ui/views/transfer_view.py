"""TransferView — live progress screen shown while a transfer runs."""

from __future__ import annotations

from typing import Callable

import customtkinter as ctk

from pg_turbo_sync.domain.models import (
    JobStatus,
    LogLevel,
    ProgressEvent,
    RetainedDump,
    Stage,
    TransferResult,
)
from pg_turbo_sync.ui.theme import T
from pg_turbo_sync.ui.widgets.log_console import LogConsole

# Fraction of total progress each stage contributes.
_STAGE_WEIGHT = {
    Stage.VALIDATING: 0.05,
    Stage.PREFLIGHT:  0.05,
    Stage.DUMPING:    0.45,
    Stage.RESTORING:  0.43,
    Stage.CLEANUP:    0.01,
    Stage.DONE:       0.01,
}
_STAGE_CUMULATIVE: dict[Stage, float] = {}
_acc = 0.0
for _s, _w in _STAGE_WEIGHT.items():
    _STAGE_CUMULATIVE[_s] = _acc
    _acc += _w


class TransferView(ctk.CTkFrame):
    """Shows progress bar, live log, stage label, and Cancel / Retry / Back buttons."""

    def __init__(
        self,
        master: ctk.CTkBaseClass,
        on_cancel: Callable[[], None],
        on_retry: Callable[[RetainedDump], None],
        on_back: Callable[[], None],
        **kwargs: object,
    ) -> None:
        super().__init__(master, fg_color=T.BG, **kwargs)  # type: ignore[arg-type]
        self._on_cancel = on_cancel
        self._on_retry = on_retry
        self._on_back = on_back
        self._retained_dump: RetainedDump | None = None
        self._build()

    # ------------------------------------------------------------------
    def _build(self) -> None:
        self.grid_columnconfigure(0, weight=1)
        self.grid_rowconfigure(2, weight=1)

        # Title + stage label
        header = ctk.CTkFrame(self, fg_color="transparent")
        header.grid(row=0, column=0, sticky="ew", padx=T.PAD_LG, pady=(T.PAD_LG, T.PAD_SM))
        header.grid_columnconfigure(1, weight=1)

        ctk.CTkLabel(header, text="Transfer Progress",
                     font=(T.FONT_FAMILY, 18, "bold"), text_color=T.TEXT).grid(
            row=0, column=0, sticky="w"
        )
        self._stage_var = ctk.StringVar(value="Starting…")
        ctk.CTkLabel(header, textvariable=self._stage_var,
                     font=T.FONT_SMALL, text_color=T.TEXT_DIM).grid(
            row=0, column=1, sticky="e"
        )

        # Progress bar
        self._progress = ctk.CTkProgressBar(
            self, mode="determinate",
            fg_color=T.SURFACE_2, progress_color=T.ACCENT,
            corner_radius=4, height=8,
        )
        self._progress.set(0)
        self._progress.grid(row=1, column=0, sticky="ew",
                            padx=T.PAD_LG, pady=(0, T.PAD_SM))

        # Log console
        self._log = LogConsole(self)
        self._log.grid(row=2, column=0, sticky="nsew",
                       padx=T.PAD_LG, pady=(0, T.PAD_SM))

        # Status label
        self._status_var = ctk.StringVar()
        self._status_label = ctk.CTkLabel(
            self, textvariable=self._status_var,
            font=T.FONT_BODY, text_color=T.TEXT,
        )
        self._status_label.grid(row=3, column=0, pady=(0, T.PAD_SM))

        # Buttons
        btn_row = ctk.CTkFrame(self, fg_color="transparent")
        btn_row.grid(row=4, column=0, pady=(0, T.PAD_LG))

        self._cancel_btn = ctk.CTkButton(
            btn_row, text="Cancel",
            fg_color=T.DANGER, hover_color="#b84444",
            text_color="#fff", font=T.FONT_BODY,
            corner_radius=T.RADIUS, width=120,
            command=self._on_cancel,
        )
        self._cancel_btn.pack(side="left", padx=T.PAD_SM)

        self._retry_btn = ctk.CTkButton(
            btn_row, text="Retry Restore",
            fg_color=T.WARNING, hover_color="#b88444",
            text_color="#fff", font=T.FONT_BODY,
            corner_radius=T.RADIUS, width=140,
            command=self._handle_retry,
        )
        self._retry_btn.pack(side="left", padx=T.PAD_SM)
        self._retry_btn.configure(state="disabled")

        self._back_btn = ctk.CTkButton(
            btn_row, text="← New Transfer",
            fg_color=T.SURFACE, hover_color=T.BORDER,
            text_color=T.TEXT, font=T.FONT_BODY,
            corner_radius=T.RADIUS, width=140,
            command=self._on_back,
        )
        self._back_btn.pack(side="left", padx=T.PAD_SM)
        self._back_btn.configure(state="disabled")

    # ------------------------------------------------------------------
    def reset(self) -> None:
        self._log.clear()
        self._progress.set(0)
        self._stage_var.set("Starting…")
        self._status_var.set("")
        self._retained_dump = None
        self._cancel_btn.configure(state="normal")
        self._retry_btn.configure(state="disabled")
        self._back_btn.configure(state="disabled")

    def on_event(self, event: ProgressEvent) -> None:
        self._log.append(f"[{event.stage.value}] {event.message}", event.level)
        self._stage_var.set(event.stage.value.replace("_", " ").title())

        # Advance progress bar based on stage.
        base = _STAGE_CUMULATIVE.get(event.stage, 0.0)
        weight = _STAGE_WEIGHT.get(event.stage, 0.0)
        if event.fraction is not None:
            frac = base + weight * event.fraction
        else:
            frac = base + weight * 0.5
        self._progress.set(min(frac, 1.0))

    def on_result(self, result: TransferResult) -> None:
        self._cancel_btn.configure(state="disabled")
        self._back_btn.configure(state="normal")

        if result.status is JobStatus.COMPLETED:
            self._progress.set(1.0)
            self._progress.configure(progress_color=T.SUCCESS)
            self._status_var.set(
                f"Completed in {result.duration_seconds:.1f}s"
            )
        elif result.status is JobStatus.RESTORE_FAILED and result.retained_dump:
            self._retained_dump = result.retained_dump
            self._progress.configure(progress_color=T.WARNING)
            self._status_var.set("Restore failed — local dump retained. You can retry.")
            self._retry_btn.configure(state="normal")
        elif result.status is JobStatus.CANCELLED:
            self._progress.configure(progress_color=T.TEXT_DIM)
            self._status_var.set("Cancelled.")
        else:
            self._progress.configure(progress_color=T.DANGER)
            self._status_var.set(f"Failed: {result.error or 'Unknown error'}")

    def _handle_retry(self) -> None:
        if self._retained_dump:
            self._retry_btn.configure(state="disabled")
            self._cancel_btn.configure(state="normal")
            self._back_btn.configure(state="disabled")
            self._progress.configure(progress_color=T.ACCENT)
            self._on_retry(self._retained_dump)
