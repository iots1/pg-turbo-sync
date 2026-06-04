"""Design tokens — single source of truth for colours, fonts, and spacing.

Usage::

    from pg_turbo_sync.ui.theme import T
    label = ctk.CTkLabel(parent, text="Hi", font=T.FONT_BODY, text_color=T.TEXT)
"""

from __future__ import annotations

import customtkinter as ctk


class T:
    """Minimal dark-first design system (8-pt grid, one accent)."""

    # -- palette (dark mode) -----------------------------------------------
    BG = "#0f1117"          # window background
    SURFACE = "#1a1d27"     # card / panel background
    SURFACE_2 = "#22263a"   # input field background
    BORDER = "#2e3350"      # subtle border
    ACCENT = "#4f8ef7"      # primary interactive colour
    ACCENT_HOVER = "#3a72d8"
    DANGER = "#e05c5c"
    SUCCESS = "#4caf74"
    WARNING = "#e0a85c"
    TEXT = "#e8eaf0"
    TEXT_DIM = "#7a7f99"

    # -- spacing (8-pt grid) -----------------------------------------------
    PAD = 16        # standard internal padding
    PAD_SM = 8
    PAD_LG = 24
    RADIUS = 10     # corner radius for cards/buttons

    # -- fonts -------------------------------------------------------------
    FONT_FAMILY = "Inter"   # falls back to system sans-serif at runtime

    FONT_TITLE: tuple[str, int, str]
    FONT_BODY: tuple[str, int]
    FONT_SMALL: tuple[str, int]
    FONT_MONO: tuple[str, int]

    @classmethod
    def init(cls) -> None:
        """Call once after ctk.set_appearance_mode() to materialise font tuples."""
        cls.FONT_TITLE = (cls.FONT_FAMILY, 16, "bold")
        cls.FONT_BODY  = (cls.FONT_FAMILY, 13)
        cls.FONT_SMALL = (cls.FONT_FAMILY, 11)
        cls.FONT_MONO  = ("Menlo", 12)

    # -- helpers -----------------------------------------------------------
    @staticmethod
    def apply_global() -> None:
        """Set CTk appearance and colour theme."""
        ctk.set_appearance_mode("dark")
        ctk.set_default_color_theme("blue")
        T.init()
