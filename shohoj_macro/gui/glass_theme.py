"""
Modern Dark Fluent & Linear-Inspired Theme Tokens (v3.0.0)
Zinc/Slate aesthetic with crisp borders, subtle elevation, and semantic accents.
"""

import tkinter as tk
import customtkinter as ctk

class GlassTheme:
    DARK_PALETTE = {
        "BG_DARK": "#111318",
        "SURFACE_BASE": "#181B21",
        "CARD_BG": "#1D2026",
        "CARD_BG_SECONDARY": "#252932",
        "CARD_BG_ELEVATED": "#2E333E",
        "CARD_BG_HOVER": "#343A46",
        "CARD_BORDER": "#2D313B",
        "CARD_BORDER_LIGHT": "#434957",
        "CARD_BORDER_GLOW": "#A8C7FA",
        "TEXT_PRIMARY": "#F2F4F8",
        "TEXT_SECONDARY": "#C4C9D4",
        "TEXT_MUTED": "#8B92A2",
        "ACCENT_PRIMARY": "#3B82F6",
        "ACCENT_CYAN": "#38BDF8",
        "ACCENT_BLUE": "#60A5FA",
        "ACCENT_EMERALD": "#34D399",
        "ACCENT_ORANGE": "#FBBF24",
        "ACCENT_RED": "#FB7185",
        "ACCENT_PURPLE": "#C084FC",
        "BG_SUCCESS_SUBTLE": "#064E3B",
        "TEXT_SUCCESS": "#34D399",
        "BG_DANGER_SUBTLE": "#4C0519",
        "TEXT_DANGER": "#FB7185",
        "BG_INFO_SUBTLE": "#1E293B",
        "TEXT_INFO": "#E2E8F0",
        "BG_WARN_SUBTLE": "#452405",
        "TEXT_WARN": "#FBBF24",
        "BG_PURPLE_SUBTLE": "#3B1454",
        "TEXT_PURPLE": "#C084FC",
        "DOCK_BG": "#0D0F14",
        "DOCK_TEXT": "#8B92A1",
        "DOCK_ACTIVE_BG": "#242831",
        "DOCK_ACTIVE_TEXT": "#F3F5F9",
        "PILL_PRIMARY_BG": "#F1F3F7",
        "PILL_PRIMARY_TEXT": "#12141A",
    }

    LIGHT_PALETTE = {
        "BG_DARK": "#ECEEF2",
        "SURFACE_BASE": "#F5F6F8",
        "CARD_BG": "#FFFFFF",
        "CARD_BG_SECONDARY": "#F3F4F6",
        "CARD_BG_ELEVATED": "#E5E7EB",
        "CARD_BG_HOVER": "#E9ECEF",
        "CARD_BORDER": "#E2E5EB",
        "CARD_BORDER_LIGHT": "#D1D5DB",
        "CARD_BORDER_GLOW": "#111318",
        "TEXT_PRIMARY": "#111318",
        "TEXT_SECONDARY": "#4B5563",
        "TEXT_MUTED": "#8E95A2",
        "ACCENT_PRIMARY": "#111318",
        "ACCENT_CYAN": "#0284C7",
        "ACCENT_BLUE": "#2563EB",
        "ACCENT_EMERALD": "#059669",
        "ACCENT_ORANGE": "#D97706",
        "ACCENT_RED": "#E11D48",
        "ACCENT_PURPLE": "#7E22CE",
        "BG_SUCCESS_SUBTLE": "#ECFDF5",
        "TEXT_SUCCESS": "#047857",
        "BG_DANGER_SUBTLE": "#FFF1F2",
        "TEXT_DANGER": "#BE123C",
        "BG_INFO_SUBTLE": "#EFF6FF",
        "TEXT_INFO": "#1D4ED8",
        "BG_WARN_SUBTLE": "#FFFBEB",
        "TEXT_WARN": "#B45309",
        "BG_PURPLE_SUBTLE": "#FAF5FF",
        "TEXT_PURPLE": "#7E22CE",
        "DOCK_BG": "#181A1F",
        "DOCK_TEXT": "#9CA3AF",
        "DOCK_ACTIVE_BG": "#2E323B",
        "DOCK_ACTIVE_TEXT": "#FFFFFF",
        "PILL_PRIMARY_BG": "#111318",
        "PILL_PRIMARY_TEXT": "#FFFFFF",
    }

    CURRENT_THEME = "dark"

    # Default Dark & White Surfaces & Canvas
    BG_DARK = DARK_PALETTE["BG_DARK"]
    SURFACE_BASE = DARK_PALETTE["SURFACE_BASE"]
    CARD_BG = DARK_PALETTE["CARD_BG"]
    CARD_BG_SECONDARY = DARK_PALETTE["CARD_BG_SECONDARY"]
    CARD_BG_ELEVATED = DARK_PALETTE["CARD_BG_ELEVATED"]
    CARD_BG_HOVER = DARK_PALETTE["CARD_BG_HOVER"]

    # Borders & Outlines
    CARD_BORDER = DARK_PALETTE["CARD_BORDER"]
    CARD_BORDER_LIGHT = DARK_PALETTE["CARD_BORDER_LIGHT"]
    CARD_BORDER_GLOW = DARK_PALETTE["CARD_BORDER_GLOW"]

    # Text Hierarchy
    TEXT_PRIMARY = DARK_PALETTE["TEXT_PRIMARY"]
    TEXT_SECONDARY = DARK_PALETTE["TEXT_SECONDARY"]
    TEXT_MUTED = DARK_PALETTE["TEXT_MUTED"]

    # Semantic Accents
    ACCENT_PRIMARY = DARK_PALETTE["ACCENT_PRIMARY"]
    ACCENT_CYAN = DARK_PALETTE["ACCENT_CYAN"]
    ACCENT_BLUE = DARK_PALETTE["ACCENT_BLUE"]
    ACCENT_EMERALD = DARK_PALETTE["ACCENT_EMERALD"]
    ACCENT_ORANGE = DARK_PALETTE["ACCENT_ORANGE"]
    ACCENT_RED = DARK_PALETTE["ACCENT_RED"]
    ACCENT_PURPLE = DARK_PALETTE["ACCENT_PURPLE"]

    # Subdued Badges & Action Backgrounds
    BG_SUCCESS_SUBTLE = DARK_PALETTE["BG_SUCCESS_SUBTLE"]
    TEXT_SUCCESS = DARK_PALETTE["TEXT_SUCCESS"]
    BG_DANGER_SUBTLE = DARK_PALETTE["BG_DANGER_SUBTLE"]
    TEXT_DANGER = DARK_PALETTE["TEXT_DANGER"]
    BG_INFO_SUBTLE = DARK_PALETTE["BG_INFO_SUBTLE"]
    TEXT_INFO = DARK_PALETTE["TEXT_INFO"]
    BG_WARN_SUBTLE = DARK_PALETTE["BG_WARN_SUBTLE"]
    TEXT_WARN = DARK_PALETTE["TEXT_WARN"]
    BG_PURPLE_SUBTLE = DARK_PALETTE["BG_PURPLE_SUBTLE"]
    TEXT_PURPLE = DARK_PALETTE["TEXT_PURPLE"]
    DOCK_BG = DARK_PALETTE["DOCK_BG"]
    DOCK_TEXT = DARK_PALETTE["DOCK_TEXT"]
    DOCK_ACTIVE_BG = DARK_PALETTE["DOCK_ACTIVE_BG"]
    DOCK_ACTIVE_TEXT = DARK_PALETTE["DOCK_ACTIVE_TEXT"]
    PILL_PRIMARY_BG = DARK_PALETTE["PILL_PRIMARY_BG"]
    PILL_PRIMARY_TEXT = DARK_PALETTE["PILL_PRIMARY_TEXT"]

    FONT_FAMILY = "Segoe UI"
    FONT_FAMILY_CODE = "Consolas"

    @classmethod
    def set_theme(cls, mode: str = "dark"):
        mode_norm = "light" if str(mode).lower() == "light" else "dark"
        cls.CURRENT_THEME = mode_norm
        palette = cls.LIGHT_PALETTE if mode_norm == "light" else cls.DARK_PALETTE
        for k, v in palette.items():
            setattr(cls, k, v)
        ctk.set_appearance_mode("light" if mode_norm == "light" else "dark")

    @classmethod
    def apply_global_settings(cls, mode: str = "dark"):
        cls.set_theme(mode)
        ctk.set_default_color_theme("blue")
        # Material You (M3) expressive rounded geometry across all CustomTkinter components
        m3_radii = {
            "CTkFrame": 18,
            "CTkButton": 12,
            "CTkEntry": 10,
            "CTkOptionMenu": 10,
            "CTkComboBox": 10,
            "CTkSegmentedButton": 12,
            "CTkScrollbar": 8,
            "CTkTextbox": 14,
            "CTkTabview": 16,
        }
        for widget_name in ctk.ThemeManager.theme:
            if isinstance(ctk.ThemeManager.theme[widget_name], dict):
                if widget_name == "CTkSwitch":
                    ctk.ThemeManager.theme[widget_name]["corner_radius"] = 1000
                    ctk.ThemeManager.theme[widget_name]["button_corner_radius"] = 1000
                    continue
                target_r = m3_radii.get(widget_name, 8)
                for k in list(ctk.ThemeManager.theme[widget_name].keys()):
                    if "corner_radius" in k:
                        ctk.ThemeManager.theme[widget_name][k] = target_r


class GlassCard(ctk.CTkFrame):
    """Tessel-inspired card container with generous rounded corners and subtle hairline border."""
    def __init__(self, master, **kwargs):
        super().__init__(
            master,
            fg_color=kwargs.pop("fg_color", GlassTheme.CARD_BG),
            border_color=kwargs.pop("border_color", GlassTheme.CARD_BORDER),
            border_width=kwargs.pop("border_width", 1),
            corner_radius=kwargs.pop("corner_radius", 20),
            **kwargs
        )


class GlassButton(ctk.CTkButton):
    """Pill-styled tonal action button."""
    def __init__(self, master, **kwargs):
        accent = kwargs.pop("accent_color", GlassTheme.ACCENT_PRIMARY)
        super().__init__(
            master,
            corner_radius=kwargs.pop("corner_radius", 14),
            fg_color=kwargs.pop("fg_color", accent),
            hover_color=kwargs.pop("hover_color", GlassTheme.CARD_BG_HOVER),
            font=kwargs.pop("font", ctk.CTkFont(family=GlassTheme.FONT_FAMILY, size=11, weight="bold")),
            height=kwargs.pop("height", 32),
            **kwargs
        )


class ModernBadge(ctk.CTkFrame):
    """Pill badge with status text."""
    def __init__(self, master, text: str, bg_color: str, text_color: str, dot_color: str = None, **kwargs):
        super().__init__(
            master,
            fg_color=bg_color,
            corner_radius=kwargs.pop("corner_radius", 100),
            border_width=0,
            **kwargs
        )
        self.label = ctk.CTkLabel(
            self,
            text=text,
            font=ctk.CTkFont(family=GlassTheme.FONT_FAMILY, size=10, weight="bold"),
            text_color=text_color,
        )
        self.label.pack(side="left", padx=8, pady=2)

    def set_text(self, text: str, text_color: str = None):
        self.label.configure(text=text)
        if text_color:
            self.label.configure(text_color=text_color)


class GlassTooltip:
    """Lightweight modern hover tooltip for buttons and widgets."""
    def __init__(self, widget, text: str, delay_ms: int = 350):
        self.widget = widget
        self.text = text
        self.delay_ms = delay_ms
        self.tip_window = None
        self._after_id = None

        self.widget.bind("<Enter>", self._on_enter)
        self.widget.bind("<Leave>", self._on_leave)
        self.widget.bind("<ButtonPress>", self._on_leave)

    def _on_enter(self, event=None):
        self._schedule()

    def _on_leave(self, event=None):
        self._cancel()
        self._hide()

    def _schedule(self):
        self._cancel()
        self._after_id = self.widget.after(self.delay_ms, self._show)

    def _cancel(self):
        if self._after_id:
            self.widget.after_cancel(self._after_id)
            self._after_id = None

    def _show(self):
        if self.tip_window or not self.text:
            return

        x = self.widget.winfo_rootx() + (self.widget.winfo_width() // 2)
        y = self.widget.winfo_rooty() + self.widget.winfo_height() + 6

        self.tip_window = tw = tk.Toplevel(self.widget)
        tw.wm_overrideredirect(True)
        tw.wm_attributes("-topmost", True)
        tw.config(bg="#010204")
        tw.wm_attributes("-transparentcolor", "#010204")

        frame = tk.Frame(tw, bg=GlassTheme.CARD_BG_SECONDARY, highlightbackground=GlassTheme.CARD_BORDER_LIGHT, highlightthickness=1, bd=0)
        frame.pack(padx=1, pady=1)

        lbl = tk.Label(
            frame,
            text=self.text,
            justify="left",
            background=GlassTheme.CARD_BG_SECONDARY,
            foreground=GlassTheme.TEXT_PRIMARY,
            font=("Segoe UI", 9),
            padx=8,
            pady=4,
        )
        lbl.pack()

        tw.wm_geometry(f"+{x - 30}+{y}")

    def _hide(self):
        if self.tip_window:
            self.tip_window.destroy()
            self.tip_window = None


# Apply zero-radius modern theme immediately on import
GlassTheme.apply_global_settings()


