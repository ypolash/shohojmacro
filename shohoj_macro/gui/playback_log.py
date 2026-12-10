"""
Ring-Buffered Real-Time Execution Log (v3.0.0 Modernized)
Displays timestamped macro execution activity with color-coded badges and Cascadia font.
"""

import threading
import tkinter as tk
import customtkinter as ctk
from datetime import datetime
from shohoj_macro.gui.glass_theme import GlassTheme, GlassCard


class PlaybackLogPanel(GlassCard):
    """Execution log with rolling ring buffer to avoid memory leaks."""

    def __init__(self, master, max_lines: int = 500, **kwargs):
        super().__init__(master, **kwargs)
        self.max_lines = max_lines

        # Header
        self.header_frame = ctk.CTkFrame(self, fg_color="transparent")
        self.header_frame.pack(fill="x", padx=12, pady=(10, 6))

        self.title_label = ctk.CTkLabel(
            self.header_frame,
            text="📋 Execution & Activity Log",
            font=ctk.CTkFont(family=GlassTheme.FONT_FAMILY, size=12, weight="bold"),
            text_color=GlassTheme.TEXT_PRIMARY,
        )
        self.title_label.pack(side="left")

        self.btn_clear = ctk.CTkButton(
            self.header_frame,
            text="Clear Log",
            width=68,
            height=24,
            corner_radius=10,
            fg_color=GlassTheme.CARD_BG_SECONDARY,
            hover_color=GlassTheme.CARD_BG_HOVER,
            text_color=GlassTheme.TEXT_MUTED,
            font=ctk.CTkFont(family=GlassTheme.FONT_FAMILY, size=10, weight="bold"),
            command=self.clear,
        )
        self.btn_clear.pack(side="right")

        # Container for text area
        text_container = ctk.CTkFrame(
            self,
            fg_color=GlassTheme.CARD_BG,
            border_color=GlassTheme.CARD_BORDER,
            border_width=1,
            corner_radius=8,
        )
        text_container.pack(fill="both", expand=True, padx=10, pady=(0, 10))

        # Text Widget
        self.text_widget = tk.Text(
            text_container,
            bg=GlassTheme.CARD_BG,
            fg=GlassTheme.TEXT_PRIMARY,
            insertbackground=GlassTheme.ACCENT_PRIMARY,
            font=("Cascadia Code", 9) if True else ("Consolas", 9),
            wrap="word",
            bd=0,
            highlightthickness=0,
            padx=8,
            pady=8,
        )
        self.text_widget.pack(fill="both", expand=True)

        # Tag configurations (Modern Linear / Terminal Palette)
        self.text_widget.tag_config("time", foreground="#64748B")
        self.text_widget.tag_config("INFO", foreground="#38BDF8")
        self.text_widget.tag_config("WARN", foreground="#FBBF24")
        self.text_widget.tag_config("ERROR", foreground="#FB7185")
        self.text_widget.tag_config("SUCCESS", foreground="#34D399")

        self._line_count = 0

    def log(self, message: str, level: str = "INFO"):
        """Appends a new line to the execution log thread-safely."""
        if threading.current_thread() is not threading.main_thread():
            self.after(0, lambda: self.log(message, level))
            return

        self.text_widget.config(state="normal")
        timestamp = datetime.now().strftime("%H:%M:%S.%f")[:-3]

        self.text_widget.insert("end", f"[{timestamp}] ", "time")
        self.text_widget.insert("end", f"[{level}] ", level)
        self.text_widget.insert("end", f"{message}\n")

        self._line_count += 1
        if self._line_count > self.max_lines:
            # Delete oldest line
            self.text_widget.delete("1.0", "2.0")
            self._line_count -= 1

        self.text_widget.see("end")
        self.text_widget.config(state="disabled")

    def clear(self):
        """Clears the log buffer thread-safely."""
        if threading.current_thread() is not threading.main_thread():
            self.after(0, self.clear)
            return

        self.text_widget.config(state="normal")
        self.text_widget.delete("1.0", "end")
        self._line_count = 0
        self.text_widget.config(state="disabled")

