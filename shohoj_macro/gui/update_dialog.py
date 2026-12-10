"""
Shohoj Macro - Update Download & Installation Progress Dialog (v2.7.0 Enterprise)
Displays non-blocking live progress percentage, download speed, and error recovery.
"""

import threading
import time
import webbrowser
import tkinter as tk
import customtkinter as ctk
from typing import Optional, Dict, Any
from shohoj_macro.gui.glass_theme import GlassTheme, GlassCard, GlassButton
from shohoj_macro.core.updater import UpdateChecker


class UpdateDownloadDialog(ctk.CTkToplevel):
    """
    Sleek glassmorphic download dialog for remote updates.
    Runs download on a background worker thread, updating progress at 60fps
    without freezing the main Tkinter message loop.
    """

    def __init__(self, master, update_info: Dict[str, Any]):
        super().__init__(master)
        self.update_info = update_info
        self.ver = update_info.get("version", "2.7.0")
        self.download_url = update_info.get("download_url", "")
        self.html_url = update_info.get("html_url", "https://github.com/ypolash/shohojmacro/releases")

        self.title(f"Shohoj Macro - Updating to v{self.ver}")
        self.geometry("480x280")
        self.resizable(False, False)
        self.configure(fg_color=GlassTheme.BG_DARK)

        # Center on screen
        self.update_idletasks()
        try:
            x = master.winfo_x() + (master.winfo_width() // 2) - 240
            y = master.winfo_y() + (master.winfo_height() // 2) - 140
            self.geometry(f"+{x}+{y}")
        except Exception:
            pass

        self.transient(master)
        self.grab_set()

        self._cancel_event = threading.Event()
        self._build_ui()
        self._start_download()

    def _build_ui(self):
        self.card = GlassCard(self)
        self.card.pack(fill="both", expand=True, padx=16, pady=16)

        # Title / Header
        self.lbl_title = ctk.CTkLabel(
            self.card,
            text=f"🚀 Downloading Update v{self.ver}",
            font=ctk.CTkFont(family=GlassTheme.FONT_FAMILY, size=15, weight="bold"),
            text_color=GlassTheme.TEXT_PRIMARY,
        )
        self.lbl_title.pack(anchor="w", padx=16, pady=(16, 4))

        self.lbl_subtitle = ctk.CTkLabel(
            self.card,
            text="Downloading standalone release package from GitHub...",
            font=ctk.CTkFont(size=11),
            text_color=GlassTheme.TEXT_SECONDARY,
        )
        self.lbl_subtitle.pack(anchor="w", padx=16, pady=(0, 14))

        # Progress Bar
        self.progress_bar = ctk.CTkProgressBar(
            self.card,
            height=12,
            corner_radius=8,
            progress_color=GlassTheme.ACCENT_CYAN,
            fg_color=GlassTheme.CARD_BG_SECONDARY,
        )
        self.progress_bar.pack(fill="x", padx=16, pady=(0, 8))
        self.progress_bar.set(0.0)

        # Status & Speed Label
        self.lbl_status = ctk.CTkLabel(
            self.card,
            text="Connecting to GitHub CDN...",
            font=ctk.CTkFont(size=11),
            text_color=GlassTheme.TEXT_SECONDARY,
        )
        self.lbl_status.pack(anchor="w", padx=16, pady=(0, 16))

        # Button row
        self.btn_frame = ctk.CTkFrame(self.card, fg_color="transparent")
        self.btn_frame.pack(fill="x", padx=16, pady=(0, 12), side="bottom")

        self.btn_cancel = ctk.CTkButton(
            self.btn_frame,
            text="Cancel",
            command=self._cancel,
            fg_color=GlassTheme.CARD_BG_SECONDARY,
            hover_color="#3A181C",
            text_color=GlassTheme.TEXT_PRIMARY,
            height=30,
            font=ctk.CTkFont(size=11),
        )
        self.btn_cancel.pack(side="right", padx=(6, 0))

        self.btn_browser = ctk.CTkButton(
            self.btn_frame,
            text="🌐 Download in Browser",
            command=self._open_browser,
            fg_color=GlassTheme.CARD_BG_SECONDARY,
            hover_color="#2E3A59",
            text_color=GlassTheme.TEXT_SECONDARY,
            height=30,
            font=ctk.CTkFont(size=11),
        )
        self.btn_browser.pack(side="right")

    def _open_browser(self):
        webbrowser.open(self.html_url)
        self._cancel()

    def _cancel(self):
        self._cancel_event.set()
        self.lbl_status.configure(text="Cancelling update...")
        self.after(300, self.destroy)

    def _start_download(self):
        def worker():
            t0 = time.time()

            def on_progress(downloaded: int, total: int, speed: float):
                if self._cancel_event.is_set():
                    return
                frac = (downloaded / total) if total > 0 else 0.0
                dl_mb = downloaded / (1024 * 1024)
                tot_mb = total / (1024 * 1024)
                speed_mb = speed / (1024 * 1024)
                percent = frac * 100

                status_text = f"{dl_mb:.1f} MB / {tot_mb:.1f} MB ({percent:.1f}%) • {speed_mb:.2f} MB/s"

                def update_ui():
                    try:
                        self.progress_bar.set(frac)
                        self.lbl_status.configure(text=status_text)
                    except Exception:
                        pass

                self.after(0, update_ui)

            try:
                zip_path = UpdateChecker.download_update_package(
                    self.download_url,
                    progress_callback=on_progress,
                    cancel_event=self._cancel_event
                )

                if self._cancel_event.is_set():
                    return

                def on_done():
                    self.lbl_title.configure(text="✅ Download Complete!", text_color=GlassTheme.ACCENT_EMERALD)
                    self.lbl_status.configure(text="Installing update and restarting Shohoj Macro...")
                    self.progress_bar.set(1.0)
                    self.btn_cancel.configure(state="disabled")
                    self.after(1000, lambda: UpdateChecker.launch_updater_batch(zip_path))

                self.after(0, on_done)

            except Exception as e:
                if self._cancel_event.is_set():
                    return
                err_msg = str(e)

                def on_error():
                    self.lbl_title.configure(text="❌ Update Download Failed", text_color=GlassTheme.ACCENT_RED)
                    self.lbl_status.configure(
                        text=f"Error: {err_msg[:60]}\nPlease download manually from GitHub.",
                        text_color=GlassTheme.ACCENT_RED
                    )
                    self.btn_cancel.configure(text="Close", fg_color=GlassTheme.CARD_BG_SECONDARY)
                    self.btn_browser.configure(fg_color=GlassTheme.ACCENT_BLUE, text_color="#FFFFFF")

                self.after(0, on_error)

        t = threading.Thread(target=worker, daemon=True)
        t.start()
