"""LogConsole — auto-scrolling read-only terminal-style log widget."""

from __future__ import annotations

import customtkinter as ctk

from pg_turbo_sync.domain.models import LogLevel
from pg_turbo_sync.ui.theme import T

_LEVEL_COLORS = {
    LogLevel.INFO:    T.TEXT,
    LogLevel.WARNING: "#e0a85c",
    LogLevel.ERROR:   "#e05c5c",
}


class LogConsole(ctk.CTkTextbox):
    def __init__(self, master: ctk.CTkBaseClass, **kwargs: object) -> None:
        super().__init__(
            master,
            font=T.FONT_MONO,
            fg_color=T.SURFACE_2,
            text_color=T.TEXT,
            border_color=T.BORDER,
            border_width=1,
            corner_radius=T.RADIUS,
            wrap="word",
            state="disabled",
            **kwargs,  # type: ignore[arg-type]
        )
        for level, color in _LEVEL_COLORS.items():
            self._textbox.tag_config(level.value, foreground=color)

    def append(self, text: str, level: LogLevel = LogLevel.INFO) -> None:
        self.configure(state="normal")
        self._textbox.insert("end", text + "\n", level.value)
        self._textbox.see("end")
        self.configure(state="disabled")

    def clear(self) -> None:
        self.configure(state="normal")
        self.delete("1.0", "end")
        self.configure(state="disabled")
