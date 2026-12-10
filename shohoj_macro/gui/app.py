"""
Shohoj Macro Studio - Main Application Window (v2.0.0 Enterprise Edition)
Developed by Polash Khan (ypolash2)
"""

import os
import sys
import tkinter as tk
from tkinter import filedialog, messagebox
import customtkinter as ctk
import winsound
from datetime import datetime

from shohoj_macro.gui.glass_theme import GlassTheme, GlassCard, GlassButton, GlassTooltip
from shohoj_macro.gui.icon_manager import IconManager
from shohoj_macro.gui.timeline_table import TimelineTableEditor
from shohoj_macro.gui.trajectory_canvas import TrajectoryCanvas
from shohoj_macro.gui.playback_log import PlaybackLogPanel
from shohoj_macro.gui.dynamic_island import DynamicIslandHUD
from shohoj_macro.gui.macro_library import MacroLibrarySidebar
from shohoj_macro.gui.browser_panel import BrowserCompanionPanel
from shohoj_macro.gui.csv_dock import CSVDockPanel
from shohoj_macro.gui.image_snipper import ScreenSnipperModal
from shohoj_macro.gui.settings_dialog import SettingsDialog
from shohoj_macro.gui.export_dialog import ExportDialog
from shohoj_macro.gui.about_dialog import AboutDialog
from shohoj_macro.gui.operation_panel import OperationStudioPanel
from shohoj_macro.gui.ai_training_wizard import AITrainingWizard
from shohoj_macro.gui.csv_trace_tab import CSVTraceTabFrame
from shohoj_macro.gui.bento_dashboard import StudioBentoDashboard

from shohoj_macro.core.events import MacroEvent, EventType
from shohoj_macro.core.recorder import MacroRecorder
from shohoj_macro.core.player import MacroPlayer, PlaybackState
from shohoj_macro.core.storage import MacroStorage
from shohoj_macro.core.exporter import MacroExporter
from shohoj_macro.core.hotkeys import GlobalHotkeyManager
from shohoj_macro.core.browser_bridge import BrowserBridgeServer
from shohoj_macro.core.settings_manager import SettingsManager
from shohoj_macro.utils.dpi_helper import init_dpi_awareness
from shohoj_macro.utils.window_effects import apply_mica
from shohoj_macro.version import __app_name__, __version__, __author__, __username__


class ShohojMacroStudio(ctk.CTk):
    """Master Application Window."""

    def __init__(self):
        super().__init__()
        self.report_callback_exception = self._on_tk_exception
        init_dpi_awareness()
        saved_theme = SettingsManager().get("ui", "theme", "dark")
        GlassTheme.apply_global_settings(saved_theme)

        self.title(f"{__app_name__} v{__version__} • Enterprise Studio")
        self.geometry("1260x780")
        self.minsize(1080, 680)
        self.configure(fg_color=GlassTheme.BG_DARK) # CTk root cannot be transparent
        # Apply Windows 11 Mica Blur
        self.after(10, lambda: apply_mica(self.winfo_id(), dark_mode=(GlassTheme.CURRENT_THEME == "dark")))

        # Core Engines
        self.recorder = MacroRecorder(on_event_recorded=self._on_event_recorded)
        self.player = MacroPlayer(
            on_step_started=self._on_step_started,
            on_loop_completed=self._on_loop_completed,
            on_playback_finished=self._on_playback_finished,
            on_log_message=self._on_log_message,
        )
        self.hotkeys = GlobalHotkeyManager(
            on_toggle_record=self._hotkey_toggle_record,
            on_toggle_play=self._hotkey_toggle_play,
            on_emergency_stop=self._hotkey_stop,
        )
        self.browser_bridge = BrowserBridgeServer()
        self.browser_bridge.on_element_picked = self._on_browser_element_picked
        self.browser_bridge.on_status_change = self._on_browser_status_change

        # v3.0 Orchestrator Engines
        from shohoj_macro.core.proxy_manager import ProxySessionManager
        from shohoj_macro.ai.openrouter_client import OpenRouterClient
        from shohoj_macro.ai.captcha_solver import ReCaptchaSolver
        from shohoj_macro.ai.orchestrator import OperationOrchestrator
        
        import os
        proxy_dir = os.path.join(os.getcwd(), "proxies")
        os.makedirs(proxy_dir, exist_ok=True)
        self.proxy_manager = ProxySessionManager(proxy_dir=proxy_dir)
        self.ai_client = OpenRouterClient()
        self.captcha_solver = ReCaptchaSolver(self.player.cdp_bridge, self.ai_client)
        
        self.orchestrator = OperationOrchestrator(
            excel_engine=self.player.csv_engine,
            proxy_manager=self.proxy_manager,
            nst_controller=self.player.nst_controller,
            macro_player=self.player,
            ai_client=self.ai_client,
            captcha_solver=self.captcha_solver,
            cdp_bridge=self.player.cdp_bridge
        )

        # Settings
        self.settings = {
            "record_hotkey": "<f8>",
            "play_hotkey": "<f9>",
            "stop_hotkey": "<f10>",
            "humanizer_enabled": True,
            "bio_rhythm_enabled": True,
            "block_physical_input": False,
            "audio_cues_enabled": True,
            "auto_popup_hud": True,
            "countdown_enabled": False,
        }

        # HUD Window instance
        self.hud_window = None

        # Build UI Structure
        self._build_main_layout()
        self._build_status_bar()

        # Start Services
        self.hotkeys.start()
        self.browser_bridge.start()

        self.protocol("WM_DELETE_WINDOW", self._on_close)
        self.log_panel.log(f"Welcome to {__app_name__} v{__version__} by {__author__} ({__username__})", "SUCCESS")
        self.log_panel.log("Zero-AI Visual State Engine & CSV Data Dock Ready.", "INFO")
        self.log_panel.log("Global Hotkeys Active: F8 (Record), F9 (Play/Pause), F10 (Emergency Stop)", "INFO")

        # Background Update Check
        from shohoj_macro.core.updater import UpdateChecker
        UpdateChecker.check_for_updates_async(self._on_update_check_result)

    def _on_tk_exception(self, exc_type, exc_value, exc_traceback):
        """Catches and logs any unhandled Tkinter callback exceptions to crash.log."""
        import traceback
        import time
        err_msg = "".join(traceback.format_exception(exc_type, exc_value, exc_traceback))
        print(f"[Tkinter Exception] {err_msg}", file=sys.stderr)
        log_entry = f"\n{'='*60}\n[{time.strftime('%Y-%m-%d %H:%M:%S')}] TKINTER CALLBACK EXCEPTION:\n{err_msg}{'='*60}\n"
        try:
            with open("crash.log", "a", encoding="utf-8") as f:
                f.write(log_entry)
        except Exception:
            pass

    def _manual_check_updates(self):
        from shohoj_macro.core.updater import UpdateChecker
        self.log_panel.log("Checking GitHub Releases API for updates...", "INFO")
        def on_res(update_info):
            if update_info:
                self._on_update_check_result(update_info)
            else:
                self.after(0, lambda: messagebox.showinfo("Shohoj Macro Updates", f"You are running the latest version (v{__version__})."))
        UpdateChecker.check_for_updates_async(on_res)

    def _on_update_check_result(self, update_info):
        if not update_info:
            return
            
        def show_dialog():
            ver = update_info.get("version")
            title = update_info.get("title")
            url = update_info.get("html_url")
            download_url = update_info.get("download_url")
            changelog = update_info.get("changelog", "")
            
            self.log_panel.log(f"🚀 Remote Update Available: v{ver} ({title})", "WARN")
            
            msg = f"A new version of Shohoj Macro is available!\n\n" \
                  f"Current Version: v{__version__}\n" \
                  f"Latest Version: v{ver}\n\n" \
                  f"Click 'Yes' to Auto-Update now, 'No' to open GitHub download page, or 'Cancel' to skip."
                  
            res = messagebox.askyesnocancel(
                "🚀 Shohoj Macro Remote Update",
                msg
            )
            
            if res is True:
                try:
                    self.log_panel.log(f"Launching Auto-Updater for v{ver}...", "INFO")
                    from shohoj_macro.gui.update_dialog import UpdateDownloadDialog
                    UpdateDownloadDialog(self, update_info)
                except Exception as e:
                    messagebox.showerror("Update Error", f"Failed to start updater: {e}\nOpening browser instead.")
                    import webbrowser
                    webbrowser.open(url)
            elif res is False:
                import webbrowser
                webbrowser.open(url)
                
        self.after(100, show_dialog)

    def _play_sound(self, sound_type="info"):

        """Plays subtle Windows audio feedback."""
        if not self.settings.get("audio_cues_enabled", True):
            return
        try:
            if sound_type == "record_start":
                winsound.Beep(880, 120)
            elif sound_type == "record_stop":
                winsound.Beep(587, 140)
            elif sound_type == "play_start":
                winsound.Beep(1046, 120)
            elif sound_type == "stop":
                winsound.Beep(440, 180)
        except Exception:
            pass

    
    def _build_main_layout(self):
        self.main_container = ctk.CTkFrame(self, fg_color="transparent")
        self.main_container.pack(fill="both", expand=True, padx=0, pady=0)

        # --- Tessel-Style Minimal Top Header ---
        self.top_header = ctk.CTkFrame(
            self.main_container,
            height=58,
            corner_radius=0,
            fg_color="transparent",
        )
        self.top_header.pack(fill="x", padx=18, pady=(10, 4))
        self.top_header.pack_propagate(False)
        self.top_header.grid_columnconfigure(0, weight=1)
        self.top_header.grid_columnconfigure(1, weight=0)
        self.top_header.grid_columnconfigure(2, weight=1)

        # Left: Brand + Compact File Pills
        hdr_left = ctk.CTkFrame(self.top_header, fg_color="transparent")
        hdr_left.grid(row=0, column=0, sticky="w")

        logo_img = IconManager.get_icon("logo", color=GlassTheme.ACCENT_CYAN, size=(24, 24))
        ctk.CTkLabel(hdr_left, image=logo_img, text="").pack(side="left", padx=(0, 8))
        ctk.CTkLabel(
            hdr_left,
            text=f"{__app_name__}",
            font=ctk.CTkFont(family=GlassTheme.FONT_FAMILY, size=15, weight="bold"),
            text_color=GlassTheme.TEXT_PRIMARY,
        ).pack(side="left", padx=(0, 12))

        def create_hdr_pill(text, command, icon_name):
            img = IconManager.get_icon(icon_name, color=GlassTheme.TEXT_SECONDARY, size=(16, 16))
            btn = ctk.CTkButton(
                hdr_left,
                text=f" {text}",
                image=img,
                compound="left",
                command=command,
                fg_color=GlassTheme.CARD_BG,
                hover_color=GlassTheme.CARD_BG_HOVER,
                text_color=GlassTheme.TEXT_SECONDARY,
                border_color=GlassTheme.CARD_BORDER,
                border_width=1,
                corner_radius=16,
                height=30,
                width=92,
                font=ctk.CTkFont(family=GlassTheme.FONT_FAMILY, size=11, weight="bold"),
            )
            btn.pack(side="left", padx=3)
            btn._icon_name = icon_name
            return btn

        self.btn_nav_open = create_hdr_pill("Open", self._open_macro_file_dialog, "open")
        self.btn_nav_save = create_hdr_pill("Save", self._save_macro, "save")
        self.btn_nav_export = create_hdr_pill("Export", self._open_export, "export")

        # Center: Large Page Title (Tessel signature)
        self.lbl_page_title = ctk.CTkLabel(
            self.top_header,
            text="Studio",
            font=ctk.CTkFont(family=GlassTheme.FONT_FAMILY, size=24, weight="bold"),
            text_color=GlassTheme.TEXT_PRIMARY,
        )
        self.lbl_page_title.grid(row=0, column=1)

        # Right: Dataset Scope Pill + Circular Utility Buttons
        hdr_right = ctk.CTkFrame(self.top_header, fg_color="transparent")
        hdr_right.grid(row=0, column=2, sticky="e")

        self.sidebar_stats_card = ctk.CTkFrame(
            hdr_right,
            fg_color=GlassTheme.CARD_BG,
            border_color=GlassTheme.CARD_BORDER,
            border_width=1,
            corner_radius=16,
            height=32,
        )
        self.sidebar_stats_card.pack(side="left", padx=(0, 8))

        self.lbl_sidebar_scope = ctk.CTkLabel(
            self.sidebar_stats_card,
            text="No dataset",
            font=ctk.CTkFont(family=GlassTheme.FONT_FAMILY, size=11, weight="bold"),
            text_color=GlassTheme.TEXT_MUTED,
        )
        self.lbl_sidebar_scope.pack(side="left", padx=(10, 6), pady=4)

        self.lbl_stat_total = ctk.CTkLabel(self.sidebar_stats_card, text="0", font=ctk.CTkFont(family=GlassTheme.FONT_FAMILY, size=11, weight="bold"), text_color=GlassTheme.TEXT_PRIMARY)
        self.lbl_stat_total.pack(side="left", padx=2)
        ctk.CTkLabel(self.sidebar_stats_card, text="/", font=ctk.CTkFont(family=GlassTheme.FONT_FAMILY, size=11), text_color=GlassTheme.TEXT_MUTED).pack(side="left")
        self.lbl_stat_done = ctk.CTkLabel(self.sidebar_stats_card, text="0", font=ctk.CTkFont(family=GlassTheme.FONT_FAMILY, size=11, weight="bold"), text_color=GlassTheme.ACCENT_EMERALD)
        self.lbl_stat_done.pack(side="left", padx=(2, 10))
        self.lbl_stat_pending = ctk.CTkLabel(self.sidebar_stats_card, text="0")  # Hidden/compat ref

        self.btn_nav_updates = ctk.CTkButton(
            hdr_right,
            text="",
            image=IconManager.get_icon("updates", color=GlassTheme.TEXT_SECONDARY, size=(18, 18)),
            width=34,
            height=34,
            corner_radius=17,
            fg_color=GlassTheme.CARD_BG,
            hover_color=GlassTheme.CARD_BG_HOVER,
            border_width=1,
            border_color=GlassTheme.CARD_BORDER,
            command=self._manual_check_updates,
        )
        self.btn_nav_updates._icon_name = "updates"
        self.btn_nav_updates.pack(side="left", padx=3)
        GlassTooltip(self.btn_nav_updates, "Check Updates")

        self.btn_nav_settings = ctk.CTkButton(
            hdr_right,
            text="",
            image=IconManager.get_icon("settings", color=GlassTheme.TEXT_SECONDARY, size=(18, 18)),
            width=34,
            height=34,
            corner_radius=17,
            fg_color=GlassTheme.CARD_BG,
            hover_color=GlassTheme.CARD_BG_HOVER,
            border_width=1,
            border_color=GlassTheme.CARD_BORDER,
            command=self._open_settings,
        )
        self.btn_nav_settings._icon_name = "settings"
        self.btn_nav_settings.pack(side="left", padx=3)
        GlassTooltip(self.btn_nav_settings, "Settings")

        is_light = GlassTheme.CURRENT_THEME == "light"
        self.btn_theme_toggle = ctk.CTkButton(
            hdr_right,
            text="",
            image=IconManager.get_icon(
                "sun" if is_light else "moon",
                color=GlassTheme.ACCENT_ORANGE if is_light else GlassTheme.ACCENT_CYAN,
                size=(18, 18),
            ),
            width=34,
            height=34,
            corner_radius=17,
            fg_color=GlassTheme.CARD_BG,
            hover_color=GlassTheme.CARD_BG_HOVER,
            border_width=1,
            border_color=GlassTheme.CARD_BORDER,
            command=self._toggle_theme,
        )
        self.btn_theme_toggle.pack(side="left", padx=(3, 0))
        GlassTooltip(self.btn_theme_toggle, "Switch Light / Dark Theme")

        # --- Main Body (Tessel Narrow Vertical Floating Icon Pill Rail + Content Area) ---
        body_frame = ctk.CTkFrame(self.main_container, fg_color="transparent")
        body_frame.pack(fill="both", expand=True, padx=0, pady=0)

        left_rail_col = ctk.CTkFrame(body_frame, width=68, fg_color="transparent")
        left_rail_col.pack(side="left", fill="y", padx=(10, 2), pady=0)
        left_rail_col.pack_propagate(False)

        self.sidebar_nav = ctk.CTkFrame(
            left_rail_col,
            width=52,
            corner_radius=26,
            fg_color=GlassTheme.CARD_BG,
            border_width=1,
            border_color=GlassTheme.CARD_BORDER,
        )
        self.sidebar_nav.place(relx=0.5, rely=0.48, anchor="center")

        def create_side_btn(tooltip_text, mode, icon_name, pad_top=4, pad_bottom=4):
            img = IconManager.get_icon(icon_name, color=GlassTheme.TEXT_SECONDARY, size=(18, 18))
            btn = ctk.CTkButton(
                self.sidebar_nav,
                text="",
                image=img,
                command=lambda m=mode: self._switch_mode(m),
                fg_color="transparent",
                hover_color=GlassTheme.CARD_BG_HOVER,
                corner_radius=19,
                width=38,
                height=38,
            )
            btn.pack(padx=7, pady=(pad_top, pad_bottom))
            btn._icon_name = icon_name
            GlassTooltip(btn, tooltip_text)
            return btn

        self.btn_nav_studio = create_side_btn("Studio", "studio", "logo", pad_top=8, pad_bottom=4)
        self.btn_nav_builder = create_side_btn("Builder", "builder", "builder", pad_top=4, pad_bottom=4)
        self.btn_nav_ops = create_side_btn("Operations", "ops", "operations", pad_top=4, pad_bottom=4)
        self.btn_nav_ai = create_side_btn("AI Co-Pilot", "ai", "ai", pad_top=4, pad_bottom=8)

        # --- Content Area ---
        self.content_area = ctk.CTkFrame(body_frame, fg_color="transparent")
        self.content_area.pack(side="right", fill="both", expand=True, padx=(2, 14), pady=(2, 6))

        # 0. Studio Bento Dashboard
        self.frame_studio = ctk.CTkFrame(self.content_area, fg_color="transparent")
        self.bento_dashboard = StudioBentoDashboard(
            self.frame_studio,
            on_open_builder=lambda: self._switch_mode("builder"),
            on_open_ops=lambda: self._switch_mode("ops"),
            on_toggle_record=self._toggle_record,
            on_toggle_play=self._toggle_play,
            on_open_macro=self._open_macro_file_dialog,
            on_save_macro=self._save_macro,
            on_load_macro_path=self._load_macro_from_path,
        )
        self.bento_dashboard.pack(fill="both", expand=True)

        # 1. Builder Mode
        self.frame_builder = ctk.CTkFrame(self.content_area, fg_color="transparent")
        self._build_builder_mode()

        # 2. Operations Mode
        self.frame_ops = ctk.CTkFrame(self.content_area, fg_color="transparent")
        self._build_ops_mode()

        # 3. AI Mode
        self.frame_ai = ctk.CTkFrame(self.content_area, fg_color="transparent")
        self._build_ai_mode()

        # Auto-load previous macro into timeline & builder canvas
        state = SettingsManager().config.get("state", {})
        last_macro = state.get("last_macro_path")
        if last_macro and os.path.exists(last_macro):
            try:
                self._load_macro_from_path(last_macro)
            except Exception:
                pass

        # Default Mode
        self._switch_mode("studio")


    def _switch_mode(self, mode):
        self.current_mode = mode
        self.frame_studio.pack_forget()
        self.frame_builder.pack_forget()
        self.frame_ops.pack_forget()
        self.frame_ai.pack_forget()

        titles = {
            "studio": "Studio",
            "builder": "Builder",
            "ops": "Operations",
            "ai": "AI Co-Pilot",
        }
        if hasattr(self, "lbl_page_title"):
            self.lbl_page_title.configure(text=titles.get(mode, "Studio"))

        nav_map = {
            "studio": (self.frame_studio, self.btn_nav_studio, "logo"),
            "builder": (self.frame_builder, self.btn_nav_builder, "builder"),
            "ops": (self.frame_ops, self.btn_nav_ops, "operations"),
            "ai": (self.frame_ai, self.btn_nav_ai, "ai"),
        }

        for m_key, (_, btn, icon_name) in nav_map.items():
            btn.configure(
                fg_color="transparent",
                hover_color=GlassTheme.CARD_BG_HOVER,
                image=IconManager.get_icon(icon_name, color=GlassTheme.TEXT_SECONDARY, size=(18, 18)),
            )

        target_frame, active_btn, active_icon = nav_map.get(mode, nav_map["studio"])
        target_frame.pack(fill="both", expand=True)
        active_btn.configure(
            fg_color=GlassTheme.PILL_PRIMARY_BG,
            hover_color=GlassTheme.PILL_PRIMARY_BG,
            image=IconManager.get_icon(active_icon, color=GlassTheme.PILL_PRIMARY_TEXT, size=(18, 18)),
        )
        if mode == "studio" and hasattr(self, "bento_dashboard"):
            self.bento_dashboard.refresh_stats(
                step_count=len(self.timeline.events) if hasattr(self, "timeline") else 0,
                humanizer=self.settings.get("humanizer_enabled", True),
            )

    def _build_builder_mode(self):
        # Top Toolbar Deck (Linear / Raycast card style)
        toolbar = GlassCard(
            self.frame_builder,
            height=54,
            corner_radius=0,
            fg_color=GlassTheme.CARD_BG,
            border_color=GlassTheme.CARD_BORDER,
        )
        toolbar.pack(fill="x", pady=(0, 10))

        # 1. Primary Action Control Group
        controls_group = ctk.CTkFrame(toolbar, fg_color="transparent")
        controls_group.pack(side="left", padx=8, pady=8)

        self.btn_record = ctk.CTkButton(
            controls_group,
            text=" Record (F8)",
            image=IconManager.get_icon("record", color=GlassTheme.ACCENT_RED, size=(12, 12)),
            compound="left",
            width=112,
            height=32,
            corner_radius=0,
            fg_color=GlassTheme.CARD_BG_SECONDARY,
            hover_color=GlassTheme.CARD_BG_HOVER,
            text_color=GlassTheme.TEXT_PRIMARY,
            border_width=1,
            border_color=GlassTheme.CARD_BORDER,
            font=ctk.CTkFont(family=GlassTheme.FONT_FAMILY, size=12, weight="bold"),
            command=self._toggle_record,
        )
        self.btn_record.pack(side="left", padx=(0, 4))
        GlassTooltip(self.btn_record, "Start or stop live input recording (F8)")

        self.btn_play = ctk.CTkButton(
            controls_group,
            text=" Play (F9)",
            image=IconManager.get_icon("play", color=GlassTheme.ACCENT_EMERALD, size=(12, 12)),
            compound="left",
            width=100,
            height=32,
            corner_radius=0,
            fg_color=GlassTheme.CARD_BG_SECONDARY,
            hover_color=GlassTheme.CARD_BG_HOVER,
            text_color=GlassTheme.TEXT_PRIMARY,
            border_width=1,
            border_color=GlassTheme.CARD_BORDER,
            font=ctk.CTkFont(family=GlassTheme.FONT_FAMILY, size=12, weight="bold"),
            command=self._toggle_play,
        )
        self.btn_play.pack(side="left", padx=4)
        GlassTooltip(self.btn_play, "Execute current sequence (F9)")

        self.btn_stop = ctk.CTkButton(
            controls_group,
            text=" Stop (F10)",
            image=IconManager.get_icon("stop", color=GlassTheme.TEXT_SECONDARY, size=(12, 12)),
            compound="left",
            width=92,
            height=32,
            corner_radius=0,
            fg_color=GlassTheme.CARD_BG_SECONDARY,
            hover_color=GlassTheme.CARD_BG_HOVER,
            text_color=GlassTheme.TEXT_SECONDARY,
            border_width=1,
            border_color=GlassTheme.CARD_BORDER,
            font=ctk.CTkFont(family=GlassTheme.FONT_FAMILY, size=12, weight="bold"),
            command=self._stop_all,
        )
        self.btn_stop.pack(side="left", padx=4)
        GlassTooltip(self.btn_stop, "Emergency stop all actions (F10)")

        # Divider
        ctk.CTkFrame(toolbar, width=1, height=28, fg_color=GlassTheme.CARD_BORDER).pack(side="left", padx=8)

        # 2. Recording Mode Option
        self.opt_rec_mode = ctk.CTkOptionMenu(
            toolbar,
            values=["Clicks & Keys (Clean)", "All Motion", "Keys Only"],
            width=150,
            height=30,
            corner_radius=0,
            fg_color=GlassTheme.CARD_BG_SECONDARY,
            button_color=GlassTheme.CARD_BG_ELEVATED,
            button_hover_color=GlassTheme.CARD_BG_HOVER,
            dropdown_fg_color=GlassTheme.CARD_BG_SECONDARY,
            dropdown_hover_color=GlassTheme.CARD_BG_HOVER,
            font=ctk.CTkFont(family=GlassTheme.FONT_FAMILY, size=12),
            command=self._on_rec_mode_changed,
        )
        self.opt_rec_mode.set("Clicks & Keys (Clean)")
        self.opt_rec_mode.pack(side="left", padx=(0, 6))

        # Divider
        ctk.CTkFrame(toolbar, width=1, height=28, fg_color=GlassTheme.CARD_BORDER).pack(side="left", padx=8)

        # 3. Loops Control
        ctk.CTkLabel(
            toolbar,
            text="Loops:",
            font=ctk.CTkFont(family=GlassTheme.FONT_FAMILY, size=12, weight="bold"),
            text_color=GlassTheme.TEXT_SECONDARY,
        ).pack(side="left", padx=(4, 4))

        self.ent_loops = ctk.CTkEntry(
            toolbar,
            width=50,
            height=30,
            corner_radius=0,
            fg_color=GlassTheme.CARD_BG_SECONDARY,
            border_color=GlassTheme.CARD_BORDER,
            font=ctk.CTkFont(family=GlassTheme.FONT_FAMILY, size=12, weight="bold"),
            justify="center",
        )
        self.ent_loops.insert(0, "1")
        self.ent_loops.pack(side="left", padx=(0, 8))

        # 4. Speed Slider Deck
        ctk.CTkLabel(
            toolbar,
            text="Speed:",
            font=ctk.CTkFont(family=GlassTheme.FONT_FAMILY, size=12, weight="bold"),
            text_color=GlassTheme.TEXT_SECONDARY,
        ).pack(side="left", padx=(4, 4))

        self.speed_slider = ctk.CTkSlider(
            toolbar,
            from_=0.2,
            to=5.0,
            number_of_steps=48,
            width=88,
            height=16,
            button_color=GlassTheme.TEXT_PRIMARY,
            progress_color=GlassTheme.ACCENT_PRIMARY,
            command=self._on_speed_changed,
        )
        self.speed_slider.set(1.0)
        self.speed_slider.pack(side="left", padx=(0, 6))

        self.lbl_speed_val = ctk.CTkLabel(
            toolbar,
            text="1.0x",
            font=ctk.CTkFont(family=GlassTheme.FONT_FAMILY, size=12, weight="bold"),
            text_color=GlassTheme.ACCENT_CYAN,
            width=32,
        )
        self.lbl_speed_val.pack(side="left", padx=(0, 6))

        # Quick Open Action on right edge
        self.btn_open_toolbar = ctk.CTkButton(
            toolbar,
            text=" Open (.shj)",
            image=IconManager.get_icon("open", color=GlassTheme.TEXT_SECONDARY, size=(14, 14)),
            compound="left",
            width=104,
            height=32,
            corner_radius=0,
            fg_color=GlassTheme.CARD_BG_SECONDARY,
            hover_color=GlassTheme.CARD_BG_HOVER,
            text_color=GlassTheme.TEXT_PRIMARY,
            border_width=1,
            border_color=GlassTheme.CARD_BORDER,
            font=ctk.CTkFont(family=GlassTheme.FONT_FAMILY, size=12),
            command=self._open_macro_file_dialog,
        )
        self.btn_open_toolbar.pack(side="right", padx=10)

        # Main Builder Content (Timeline + Right Panel)
        content = ctk.CTkFrame(self.frame_builder, fg_color="transparent")
        content.pack(fill="both", expand=True)

        self.timeline = TimelineTableEditor(
            content,
            csv_engine=self.player.csv_engine,
            on_events_modified=self._on_timeline_modified,
            on_step_selected=self._on_step_selected,
            on_trigger_snipper=self._launch_screen_snipper,
        )
        self.timeline.pack(side="left", fill="both", expand=True, padx=(0, 10))

        right_panel = ctk.CTkFrame(content, width=310, fg_color="transparent")
        right_panel.pack(side="right", fill="y")
        
        self.trajectory_canvas = TrajectoryCanvas(right_panel, width=300, height=140)
        self.trajectory_canvas.pack(fill="x", pady=(0, 8))
        
        self.library_sidebar = MacroLibrarySidebar(right_panel, width=300, on_macro_selected=self._load_macro_from_path)
        self.library_sidebar.pack(fill="both", expand=True)

    def _build_ops_mode(self):
        # 1. Top Enterprise Horizontal Toolbar (Marks 1-7, 9)
        self.ops_panel = OperationStudioPanel(
            self.frame_ops,
            orchestrator=self.orchestrator,
            log_panel=None,
            csv_engine=self.player.csv_engine,
            on_csv_dataset_changed=self._on_csv_dataset_changed,
            show_settings_callback=self._open_settings,
            on_switch_to_builder=lambda: self._switch_mode("builder"),
            on_inspect_browser=self._start_browser_inspection,
            on_toggle_logs=self._toggle_logs_drawer,
        )
        self.ops_panel.pack(fill="x", padx=0, pady=(0, 2))
        self.orchestrator.app_hwnd = self.winfo_id()

        # 2. Collapsible Bottom Activity Log Drawer (Hidden by default; toggled via status bar log icon)
        self.log_drawer_expanded = False
        self.log_drawer_frame = ctk.CTkFrame(
            self.frame_ops,
            fg_color=GlassTheme.CARD_BG,
            border_color=GlassTheme.CARD_BORDER,
            border_width=1,
            corner_radius=12,
            height=170,
        )
        self.log_drawer_frame.pack_propagate(False)

        self.log_panel = PlaybackLogPanel(self.log_drawer_frame)
        self.log_panel.pack(fill="both", expand=True, padx=4, pady=4)
        self.ops_panel.log_panel = self.log_panel

        # 3. Main Center: Full-Width CSV Data Trace Table (Mark 8)
        self.csv_trace_tab = CSVTraceTabFrame(
            self.frame_ops,
            csv_engine=self.player.csv_engine,
            on_stats_updated=self._update_sidebar_dataset_stats,
        )
        self.csv_trace_tab.pack(fill="both", expand=True, padx=0, pady=0)

        # Compatibility aliases
        self.browser_panel = self.ops_panel
        self.csv_dock = None

        # Link orchestrator callbacks
        self.orchestrator.on_log = self.ops_panel._on_log
        self.orchestrator.on_waiting_manual_step = self._on_waiting_manual_step
        self.orchestrator.on_execution_state_change = self._on_op_execution_state_change
        self.ops_panel.on_range_changed = self.csv_trace_tab.set_target_range
        self.ops_panel.on_filter_changed = self.csv_trace_tab._apply_filter
        self.csv_trace_tab.on_set_start_row = self._on_set_start_row_from_trace

        if self.player.csv_engine.is_loaded:
            self._on_csv_dataset_changed()
            self.csv_trace_tab._recount_stats()

    def _update_sidebar_dataset_stats(self, scope_str: str, total: int, completed: int, pending: int):
        if not hasattr(self, "lbl_sidebar_scope"):
            return
        if total <= 0:
            self.lbl_sidebar_scope.configure(text="No dataset", text_color=GlassTheme.TEXT_MUTED)
        elif scope_str:
            self.lbl_sidebar_scope.configure(text=scope_str, text_color=GlassTheme.ACCENT_CYAN)
        else:
            self.lbl_sidebar_scope.configure(text=f"All {total} rows", text_color=GlassTheme.ACCENT_CYAN)
        self.lbl_stat_total.configure(text=str(total))
        self.lbl_stat_done.configure(text=str(completed))
        self.lbl_stat_pending.configure(text=str(pending))
        if hasattr(self, "bento_dashboard"):
            self.bento_dashboard.refresh_stats(
                scope=scope_str or (f"All {total} rows" if total > 0 else "No dataset loaded"),
                total=total,
                done=completed,
                pending=pending,
            )

    def _toggle_theme(self):
        old_mode = GlassTheme.CURRENT_THEME
        new_mode = "light" if old_mode == "dark" else "dark"

        old_palette = GlassTheme.LIGHT_PALETTE if old_mode == "light" else GlassTheme.DARK_PALETTE
        new_palette = GlassTheme.LIGHT_PALETTE if new_mode == "light" else GlassTheme.DARK_PALETTE
        color_map = {
            old_palette[k].lower(): new_palette[k]
            for k in old_palette
            if k in new_palette and old_palette[k].lower() != new_palette[k].lower()
        }

        GlassTheme.set_theme(new_mode)
        SettingsManager().set("ui", "theme", new_mode)
        self.configure(fg_color=GlassTheme.BG_DARK)

        self._retheme_widget_tree(self, color_map)

        # Explicitly sync theme button, icons, and active navigation state after CTk appearance update
        if hasattr(self, "btn_theme_toggle"):
            self.btn_theme_toggle.configure(
                fg_color=GlassTheme.CARD_BG,
                hover_color=GlassTheme.CARD_BG_HOVER,
                border_color=GlassTheme.CARD_BORDER,
                image=IconManager.get_icon(
                    "sun" if new_mode == "light" else "moon",
                    color=GlassTheme.ACCENT_ORANGE if new_mode == "light" else GlassTheme.ACCENT_CYAN,
                    size=(20, 20),
                ),
            )
        if hasattr(self, "btn_status_logs"):
            self.btn_status_logs.configure(
                fg_color=GlassTheme.CARD_BG_SECONDARY,
                hover_color=GlassTheme.CARD_BG_HOVER,
                text_color=GlassTheme.TEXT_PRIMARY,
                border_color=GlassTheme.ACCENT_CYAN if getattr(self, "log_drawer_expanded", False) else GlassTheme.CARD_BORDER,
                image=IconManager.get_icon("logs", color=GlassTheme.ACCENT_CYAN, size=(12, 12)),
            )

        # Re-tint sidebar tool/utility icons and active workspace button
        for btn in (
            getattr(self, "btn_nav_open", None),
            getattr(self, "btn_nav_save", None),
            getattr(self, "btn_nav_export", None),
        ):
            if btn and hasattr(btn, "_icon_name"):
                btn.configure(
                    fg_color=GlassTheme.CARD_BG,
                    text_color=GlassTheme.TEXT_SECONDARY,
                    hover_color=GlassTheme.CARD_BG_HOVER,
                    border_color=GlassTheme.CARD_BORDER,
                    image=IconManager.get_icon(btn._icon_name, color=GlassTheme.TEXT_SECONDARY, size=(16, 16)),
                )
        for btn in (getattr(self, "btn_nav_updates", None), getattr(self, "btn_nav_settings", None)):
            if btn and hasattr(btn, "_icon_name"):
                btn.configure(
                    fg_color=GlassTheme.CARD_BG,
                    hover_color=GlassTheme.CARD_BG_HOVER,
                    border_color=GlassTheme.CARD_BORDER,
                    image=IconManager.get_icon(btn._icon_name, color=GlassTheme.TEXT_SECONDARY, size=(18, 18)),
                )
        if hasattr(self, "_switch_mode"):
            self._switch_mode(getattr(self, "current_mode", "builder"))

        if hasattr(self, "bento_dashboard") and hasattr(self.bento_dashboard, "apply_theme"):
            self.bento_dashboard.apply_theme()
        if hasattr(self, "ops_panel") and hasattr(self.ops_panel, "apply_theme"):
            self.ops_panel.apply_theme()
        if hasattr(self, "csv_trace_tab") and hasattr(self.csv_trace_tab, "apply_theme"):
            self.csv_trace_tab.apply_theme()
        try:
            apply_mica(self.winfo_id(), dark_mode=(new_mode == "dark"))
        except Exception:
            pass
        self.update_idletasks()

    def _retheme_widget_tree(self, root, color_map: dict):
        color_props = (
            "fg_color",
            "border_color",
            "text_color",
            "text_color_disabled",
            "hover_color",
            "button_color",
            "button_hover_color",
            "dropdown_fg_color",
            "dropdown_hover_color",
            "dropdown_text_color",
            "unselected_color",
            "unselected_hover_color",
            "selected_color",
            "selected_hover_color",
        )
        for child in root.winfo_children():
            if isinstance(child, tk.Canvas):
                try:
                    bg_val = child.cget("bg")
                    if isinstance(bg_val, str) and bg_val.lower() in color_map:
                        child.configure(bg=color_map[bg_val.lower()])
                except Exception:
                    pass
            elif hasattr(child, "cget") and hasattr(child, "configure"):
                updates = {}
                for prop in color_props:
                    try:
                        val = child.cget(prop)
                        if isinstance(val, str) and val.lower() in color_map:
                            updates[prop] = color_map[val.lower()]
                    except Exception:
                        pass
                if updates:
                    try:
                        child.configure(**updates)
                    except Exception:
                        pass
            self._retheme_widget_tree(child, color_map)

    def _toggle_logs_drawer(self):
        if not hasattr(self, 'log_drawer_frame'):
            return
        if self.log_drawer_expanded:
            self.log_drawer_frame.pack_forget()
            self.log_drawer_expanded = False
            if hasattr(self, 'btn_status_logs'):
                self.btn_status_logs.configure(border_color=GlassTheme.CARD_BORDER)
        else:
            if getattr(self, 'current_mode', 'ops') != 'ops':
                self._switch_mode('ops')
            self.log_drawer_frame.pack(side="bottom", fill="x", padx=0, pady=(2, 0), before=self.csv_trace_tab)
            self.log_drawer_expanded = True
            if hasattr(self, 'btn_status_logs'):
                self.btn_status_logs.configure(border_color=GlassTheme.ACCENT_CYAN)

    def _on_set_start_row_from_trace(self, row_num: int):
        if hasattr(self, 'ops_panel'):
            self.ops_panel.entry_start_row.delete(0, "end")
            self.ops_panel.entry_start_row.insert(0, str(row_num))
            self.ops_panel._on_range_entry_changed()
            if self.log_panel:
                self.log_panel.log(f"Start Row set to {row_num} from CSV trace.", "INFO")

    def _on_op_execution_state_change(self, state: str, curr_row: int = 0, tot_rows: int = 0):
        def _update():
            try:
                if hasattr(self, 'ops_panel'):
                    self.ops_panel.set_execution_state(state, curr_row, tot_rows)
                if hasattr(self, 'csv_trace_tab') and state == "RUNNING" and curr_row > 0:
                    self.csv_trace_tab.set_active_row(curr_row - 1)
                if self.hud_window:
                    self.hud_window.update_status(state, f"Row {curr_row}")
            except Exception:
                pass
        try:
            self.after(0, _update)
        except Exception:
            pass

    def _build_ai_mode(self):
        lbl = ctk.CTkLabel(self.frame_ai, text="🧠 AI Co-Pilot Studio", font=ctk.CTkFont(size=20, weight="bold"))
        lbl.pack(pady=20)
        
        # We will embed the AI Wizard here, or provide a launch button.
        btn_launch = GlassButton(self.frame_ai, text="Launch AI Wizard", command=self._open_wizard, height=40, font=ctk.CTkFont(size=14, weight="bold"))
        btn_launch.pack(pady=20)
        
        self.lbl_ai_status = ctk.CTkLabel(self.frame_ai, text="AI Co-Pilot is currently implemented as a floating window.\\nClick above to launch it.", text_color=GlassTheme.TEXT_SECONDARY)
        self.lbl_ai_status.pack()

    def _build_status_bar(self):
        self.status_bar = GlassCard(
            self.content_area,
            height=34,
            corner_radius=10,
            fg_color=GlassTheme.SURFACE_BASE,
            border_color=GlassTheme.CARD_BORDER,
        )
        self.status_bar.pack(fill="x", pady=(4, 4), padx=0, side="bottom")

        # Status indicator on the left
        status_left = ctk.CTkFrame(self.status_bar, fg_color="transparent")
        status_left.pack(side="left", padx=10, pady=4)

        self.lbl_status = ctk.CTkLabel(
            status_left,
            text="● Ready  •  Shohoj Macro Studio",
            font=ctk.CTkFont(family=GlassTheme.FONT_FAMILY, size=12, weight="bold"),
            text_color=GlassTheme.TEXT_SECONDARY,
        )
        self.lbl_status.pack(side="left")

        # Right controls, chips & credits
        status_right = ctk.CTkFrame(self.status_bar, fg_color="transparent")
        status_right.pack(side="right", padx=10, pady=4)

        def _sb_sep():
            ctk.CTkFrame(status_right, width=1, height=16, fg_color=GlassTheme.CARD_BORDER).pack(side="left", padx=8)

        self.switch_autoscroll = ctk.CTkSwitch(
            status_right,
            text="Auto-Scroll",
            font=ctk.CTkFont(family=GlassTheme.FONT_FAMILY, size=12, weight="bold"),
            text_color=GlassTheme.TEXT_PRIMARY,
            progress_color=GlassTheme.ACCENT_CYAN,
            corner_radius=12,
            switch_width=34,
            switch_height=18,
        )
        self.switch_autoscroll.select()
        self.switch_autoscroll.pack(side="left")
        GlassTooltip(self.switch_autoscroll, "Auto-scroll CSV table to active row")
        if hasattr(self, "csv_trace_tab") and hasattr(self.csv_trace_tab, "switch_autoscroll"):
            self.csv_trace_tab.switch_autoscroll = self.switch_autoscroll

        _sb_sep()

        self.btn_status_logs = ctk.CTkButton(
            status_right,
            text=" Logs",
            image=IconManager.get_icon("logs", color=GlassTheme.ACCENT_CYAN, size=(12, 12)),
            compound="left",
            width=64,
            height=22,
            corner_radius=8,
            fg_color=GlassTheme.CARD_BG_SECONDARY,
            hover_color=GlassTheme.CARD_BG_HOVER,
            text_color=GlassTheme.TEXT_PRIMARY,
            border_width=1,
            border_color=GlassTheme.CARD_BORDER,
            font=ctk.CTkFont(family=GlassTheme.FONT_FAMILY, size=12, weight="bold"),
            command=self._toggle_logs_drawer,
        )
        self.btn_status_logs.pack(side="left")
        GlassTooltip(self.btn_status_logs, "Toggle Execution & Activity Log")

        _sb_sep()

        chip_ff = ctk.CTkFrame(
            status_right,
            fg_color=GlassTheme.CARD_BG_SECONDARY,
            border_color=GlassTheme.CARD_BORDER,
            border_width=1,
            corner_radius=8,
            height=22,
        )
        chip_ff.pack(side="left", padx=(0, 4))
        ctk.CTkLabel(
            chip_ff,
            text=" DOM Fast-Fill",
            image=IconManager.get_icon("bolt", color=GlassTheme.ACCENT_CYAN, size=(11, 11)),
            compound="left",
            font=ctk.CTkFont(family=GlassTheme.FONT_FAMILY, size=12, weight="bold"),
            text_color=GlassTheme.ACCENT_CYAN,
        ).pack(padx=7, pady=1)

        chip_stealth = ctk.CTkFrame(
            status_right,
            fg_color=GlassTheme.CARD_BG_SECONDARY,
            border_color=GlassTheme.CARD_BORDER,
            border_width=1,
            corner_radius=8,
            height=22,
        )
        chip_stealth.pack(side="left")
        ctk.CTkLabel(
            chip_stealth,
            text=" Anti-Detect",
            image=IconManager.get_icon("shield", color=GlassTheme.ACCENT_EMERALD, size=(11, 11)),
            compound="left",
            font=ctk.CTkFont(family=GlassTheme.FONT_FAMILY, size=12, weight="bold"),
            text_color=GlassTheme.ACCENT_EMERALD,
        ).pack(padx=7, pady=1)
    # ================= Action Callbacks =================

    def _launch_screen_snipper(self):
        """Launches the interactive freeze-frame Screen Snipper."""
        self.withdraw()  # Temporarily hide studio window for clean capture

        def on_snip_completed(name: str, b64_str: str, conf: float, cx: int, cy: int):
            self.deiconify()
            # Create Visual Anchor MacroEvent
            ev = MacroEvent(
                event_type=EventType.VISUAL_ANCHOR_CLICK,
                x=cx,
                y=cy,
                template_name=name,
                template_base64=b64_str,
                confidence_threshold=conf,
                human_target_radius=8,
                delay_after_ms=200,
            )
            self.timeline.append_event_live(ev)
            self.trajectory_canvas.update_trajectory(self.timeline.get_events())
            self.log_panel.log(f"Added Visual Anchor '{name}' (Confidence: {int(conf*100)}%)", "SUCCESS")

        self.after(200, lambda: ScreenSnipperModal(self, on_snip_completed))

    def _on_csv_dataset_changed(self):
        count = self.player.csv_engine.get_row_count()
        if count > 0:
            self.ent_loops.delete(0, "end")
            self.ent_loops.insert(0, str(count))
            self.log_panel.log(f"CSV Dataset linked ({count} rows). Auto-set loops to {count}.", "SUCCESS")
            # Notify ops panel for Smart Start Row Memory
            if hasattr(self, 'ops_panel'):
                self.ops_panel.on_csv_loaded(self.player.csv_engine.filepath)
            if hasattr(self, 'csv_trace_tab'):
                self.csv_trace_tab.load_dataset()
                if hasattr(self, 'ops_panel'):
                    try:
                        s = int(self.ops_panel.entry_start_row.get().strip())
                        e = int(self.ops_panel.entry_end_row.get().strip())
                        self.csv_trace_tab.set_target_range(s, e)
                    except Exception:
                        pass
        else:
            self.log_panel.log("CSV Dataset unlinked.", "INFO")

    def _on_speed_changed(self, value):
        self.lbl_speed_val.configure(text=f"{value:.1f}x")

    def _on_rec_mode_changed(self, choice):
        if "Clean" in choice:
            self.recorder.recording_mode = "CLICKS_AND_KEYS"
        elif "Keys" in choice:
            self.recorder.recording_mode = "KEYS_ONLY"
        else:
            self.recorder.recording_mode = "ALL"
        self.log_panel.log(f"Recording Mode: {self.recorder.recording_mode}", "INFO")

    def _on_humanizer_toggle(self):
        enabled = bool(self.switch_humanizer.get())
        self.player.humanizer_enabled = enabled
        self.log_panel.log(f"Humanizer Kinematics {'Enabled' if enabled else 'Disabled'}", "INFO")

    def _on_hud_closed(self):
        self.hud_window = None

    def _show_hud_auto(self):
        if self.settings.get("auto_popup_hud", True):
            is_open = False
            if self.hud_window is not None:
                try:
                    is_open = bool(self.hud_window.winfo_exists())
                except Exception:
                    is_open = False
            if not is_open:
                try:
                    self.hud_window = DynamicIslandHUD(
                        self,
                        on_toggle_record=self._toggle_record,
                        on_toggle_play=self._toggle_play,
                        on_stop=self._stop_all,
                        on_close=self._on_hud_closed,
                    )
                except Exception:
                    self.hud_window = None

    def _toggle_record(self):
        if self.recorder.is_recording:
            events = self.recorder.stop()
            self.timeline.set_events(events)
            self.trajectory_canvas.update_trajectory(events)
            self.btn_record.configure(
                text=" Record (F8)",
                fg_color=GlassTheme.CARD_BG_SECONDARY,
                text_color=GlassTheme.TEXT_PRIMARY,
                border_color=GlassTheme.CARD_BORDER,
                image=IconManager.get_icon("record", color=GlassTheme.ACCENT_RED, size=(12, 12)),
            )
            self.lbl_status.configure(text=f"● Ready • Recording stopped ({len(events)} actions captured)")
            self.log_panel.log(f"Recording stopped ({len(events)} events captured).", "SUCCESS")
            self._play_sound("record_stop")
            if self.hud_window:
                self.hud_window.update_status("IDLE")
        else:
            if self.player.is_playing():
                self.player.stop()

            self.timeline.set_events([])
            self.trajectory_canvas.update_trajectory([])

            mode_choice = self.opt_rec_mode.get()
            rec_mode = "CLICKS_AND_KEYS" if "Clean" in mode_choice else ("KEYS_ONLY" if "Keys" in mode_choice else "ALL")

            self.recorder.start(mode=rec_mode)
            self.btn_record.configure(
                text=" Stop Rec (F8)",
                fg_color=GlassTheme.ACCENT_RED,
                text_color="#FFFFFF",
                border_color=GlassTheme.ACCENT_RED,
                image=IconManager.get_icon("stop", color="#FFFFFF", size=(12, 12)),
            )
            self.lbl_status.configure(text="● Recording inputs live... Press F8 to Stop")
            self.log_panel.log(f"Recording started ({rec_mode}). Move, click or type...", "INFO")
            self._play_sound("record_start")

            self._show_hud_auto()
            if self.hud_window:
                self.hud_window.update_status("RECORDING", "00:00", count=0)

    def _toggle_play(self):
        if self.player.is_playing():
            self.player.pause()
            self.btn_play.configure(
                text=" Resume (F9)",
                fg_color=GlassTheme.CARD_BG_SECONDARY,
                text_color=GlassTheme.ACCENT_CYAN,
                border_color=GlassTheme.ACCENT_CYAN,
                image=IconManager.get_icon("play", color=GlassTheme.ACCENT_CYAN, size=(12, 12)),
            )
            self.lbl_status.configure(text="⏸ Playback Paused • Press F9 to Resume")
            if self.hud_window:
                self.hud_window.update_status("PAUSED")
        elif self.player.is_paused():
            self.player.resume()
            self.btn_play.configure(
                text=" Pause (F9)",
                fg_color=GlassTheme.CARD_BG_SECONDARY,
                text_color=GlassTheme.TEXT_WARN,
                border_color=GlassTheme.ACCENT_ORANGE,
                image=IconManager.get_icon("pause", color=GlassTheme.ACCENT_ORANGE, size=(12, 12)),
            )
            self.lbl_status.configure(text="▶ Playback Resumed...")
            if self.hud_window:
                self.hud_window.update_status("PLAYING")
        else:
            events = self.timeline.get_events()
            if not events:
                messagebox.showwarning("No Actions", "Please record or add actions first before playing.")
                return

            try:
                loops = int(self.ent_loops.get())
            except ValueError:
                loops = 1
            speed = float(self.speed_slider.get())

            self.player.play(events, loops=loops, speed=speed)
            self.btn_play.configure(
                text=" Pause (F9)",
                fg_color=GlassTheme.CARD_BG_SECONDARY,
                text_color=GlassTheme.TEXT_WARN,
                border_color=GlassTheme.ACCENT_ORANGE,
                image=IconManager.get_icon("pause", color=GlassTheme.ACCENT_ORANGE, size=(12, 12)),
            )
            self.lbl_status.configure(text=f"▶ Playing sequence ({loops} loops at {speed:.1f}x speed)...")
            self._play_sound("play_start")

            self._show_hud_auto()
            if self.hud_window:
                self.hud_window.update_status("PLAYING", f"Loop 1/{loops}")

    def _stop_all(self):
        if hasattr(self, 'orchestrator'):
            self.orchestrator.stop()
        if self.recorder.is_recording:
            self._toggle_record()
        if self.player.is_playing() or self.player.is_paused():
            self.player.stop()
            self.btn_play.configure(
                text=" Play (F9)",
                fg_color=GlassTheme.CARD_BG_SECONDARY,
                text_color=GlassTheme.TEXT_PRIMARY,
                border_color=GlassTheme.CARD_BORDER,
                image=IconManager.get_icon("play", color=GlassTheme.ACCENT_EMERALD, size=(12, 12)),
            )
            self.lbl_status.configure(text="● Ready • Playback Stopped")
            self.log_panel.log("Playback terminated by user.", "WARN")
            self._play_sound("stop")
            if self.hud_window:
                self.hud_window.update_status("IDLE")

    def _hotkey_toggle_record(self):
        self.after(0, self._toggle_record)

    def _hotkey_toggle_play(self):
        # If the Orchestrator is running or waiting for stage / manual verification, F9 acts as Next Step / Mark Done
        if hasattr(self, 'orchestrator') and (
            getattr(self.orchestrator, 'is_waiting_manual_step', lambda: False)() or
            getattr(self.orchestrator, 'is_waiting_stage', lambda: False)()
        ):
            if hasattr(self, 'ops_panel'):
                self.after(0, self.ops_panel.resume_done_op)
                return
        self.after(0, self._toggle_play)

    def _on_waiting_manual_step(self, row_num: int):
        def _update():
            try:
                self._play_sound("record_stop")
                self.lbl_status.configure(text=f"🔔 Row {row_num} filled! Waiting for manual check... Press F9 or click 'Done'.")
                if self.hud_window:
                    self.hud_window.update_status("WAITING_MANUAL", f"Row {row_num}")
                if hasattr(self, 'csv_trace_tab'):
                    self.csv_trace_tab.set_active_row(row_num - 1)
            except Exception:
                pass
        try:
            self.after(0, _update)
        except Exception:
            pass

    def _hotkey_stop(self):
        try:
            self.after(0, self._stop_all)
        except Exception:
            pass

    def _on_event_recorded(self, ev: MacroEvent):
        def _add_live():
            try:
                self.timeline.append_event_live(ev)
                self.trajectory_canvas.update_trajectory(self.timeline.get_events())
                count = len(self.timeline.get_events())
                self.lbl_status.configure(text=f"● Recording... [{count} actions captured]")
                if self.hud_window:
                    self.hud_window.update_status("RECORDING", count=count)
            except Exception:
                pass

        try:
            self.after(0, _add_live)
        except Exception:
            pass

    def _on_step_started(self, step_idx: int, ev: MacroEvent):
        try:
            self.after(0, lambda: self.timeline.highlight_step(step_idx))
            self.after(0, lambda: self.trajectory_canvas.update_trajectory(self.timeline.get_events(), step_idx))
        except Exception:
            pass

    def _on_loop_completed(self, current: int, total: int):
        try:
            tot_str = str(total) if total > 0 else "∞"
            self.after(0, lambda: self.log_panel.log(f"Completed loop {current}/{tot_str}", "SUCCESS"))
            if self.hud_window:
                self.after(0, lambda: self.hud_window.update_status("PLAYING", f"Loop {current}/{tot_str}"))
        except Exception:
            pass

    def _on_playback_finished(self, success: bool, err: str):
        def _finish():
            self.btn_play.configure(
                text=" Play (F9)",
                fg_color=GlassTheme.CARD_BG_SECONDARY,
                text_color=GlassTheme.TEXT_PRIMARY,
                border_color=GlassTheme.CARD_BORDER,
                image=IconManager.get_icon("play", color=GlassTheme.ACCENT_EMERALD, size=(12, 12)),
            )
            if success:
                self.lbl_status.configure(text="● Ready • Playback completed successfully")
                self.log_panel.log("Playback finished successfully.", "SUCCESS")
                self._play_sound("record_stop")
            else:
                self.lbl_status.configure(text=f"● Playback aborted: {err}")
                self.log_panel.log(f"Playback failed: {err}", "ERROR")
                self._play_sound("stop")
            if self.hud_window:
                self.hud_window.update_status("IDLE")

        try:
            self.after(0, _finish)
        except Exception:
            pass

    def _on_log_message(self, msg: str, level: str):
        try:
            self.after(0, lambda: self.log_panel.log(msg, level))
        except Exception:
            pass

    def _on_timeline_modified(self):
        events = self.timeline.get_events()
        self.trajectory_canvas.update_trajectory(events)

    def _on_step_selected(self, idx: int):
        events = self.timeline.get_events()
        self.trajectory_canvas.update_trajectory(events, idx)

    def _toggle_dynamic_island(self):
        is_open = False
        if self.hud_window is not None:
            try:
                is_open = bool(self.hud_window.winfo_exists())
            except Exception:
                is_open = False

        if is_open:
            try:
                self.hud_window.destroy()
            except Exception:
                pass
            self.hud_window = None
        else:
            try:
                self.hud_window = DynamicIslandHUD(
                    self,
                    on_toggle_record=self._toggle_record,
                    on_toggle_play=self._toggle_play,
                    on_stop=self._stop_all,
                    on_close=self._on_hud_closed,
                )
            except Exception as e:
                self.hud_window = None
                self.log_panel.log(f"HUD init notice: {e}", "WARNING")

    def _start_browser_inspection(self):
        self.browser_bridge.send_broadcast({"action": "START_ELEMENT_INSPECTOR"})
        self.log_panel.log("Browser DOM Inspector activated. Click on any web element in Chrome/Edge.", "INFO")

    def _on_browser_element_picked(self, data: dict):
        def _add():
            screen_x = data.get("screenX", 500)
            screen_y = data.get("screenY", 500)
            selector = data.get("cssSelector", "")
            desc = data.get("textContent", "Web Element")
            
            if selector:
                # v3.5: Auto-create CDP action
                ev = MacroEvent(
                    event_type=EventType.CDP_PHYSICAL_INPUT,
                    selector=selector,
                    comment=f"CDP: {desc[:20]}",
                    delay_after_ms=200,
                )
                self.log_panel.log(f"Captured CDP Element: '{selector}'", "SUCCESS")
            else:
                ev = MacroEvent(
                    event_type=EventType.MOUSE_CLICK,
                    x=screen_x,
                    y=screen_y,
                    human_target_radius=10,
                    comment=f"Web: {desc}",
                    delay_after_ms=200,
                )
                self.log_panel.log(f"Captured Web Element at ({screen_x}, {screen_y})", "SUCCESS")
                
            self.timeline.append_event_live(ev)
            self.trajectory_canvas.update_trajectory(self.timeline.get_events())

        self.after(0, _add)

    def _on_browser_status_change(self, connected: bool):
        self.after(0, lambda: self.browser_panel.set_connected(connected))

    def _save_macro(self):
        events = self.timeline.get_events()
        if not events:
            messagebox.showwarning("Empty", "No actions in timeline to save.")
            return

        default_dir = MacroStorage.get_default_library_dir()
        path = filedialog.asksaveasfilename(
            initialdir=default_dir,
            defaultextension=".shj",
            filetypes=[("Shohoj Macro Files", "*.shj")],
        )
        if path:
            name = os.path.splitext(os.path.basename(path))[0]
            MacroStorage.save_macro_to_file(path, events, name=name)
            self.library_sidebar.refresh_library()
            self.log_panel.log(f"Macro saved to '{path}'", "SUCCESS")

    def _load_macro_from_path(self, path: str):
        try:
            events, meta = MacroStorage.load_macro_from_file(path)
            self.timeline.set_events(events)
            self.trajectory_canvas.update_trajectory(events)
            name = meta.get('name', os.path.basename(path))
            self.log_panel.log(f"Loaded macro '{name}' ({len(events)} actions)", "INFO")
            if hasattr(self, "bento_dashboard"):
                self.bento_dashboard.refresh_stats(macro_name=name, step_count=len(events))

            # Sync with Operation Studio Panel so macro is immediately ready for bulk execution
            if hasattr(self, 'ops_panel') and self.ops_panel:
                self.ops_panel.selected_macro_path = path
                short_m = self.ops_panel._short_name(os.path.basename(path), 16)
                self.ops_panel.lbl_macro.configure(
                    text=f" {short_m}",
                    image=IconManager.get_icon("open", color=GlassTheme.ACCENT_CYAN, size=(12, 12)),
                    text_color=GlassTheme.ACCENT_CYAN,
                )
                self.ops_panel.btn_clear_macro.pack(side="left", padx=(2, 4))
                SettingsManager().config.setdefault("state", {})["last_macro_path"] = path
                SettingsManager().save()
        except Exception as e:
            messagebox.showerror("Error", f"Failed to load macro: {e}")

    def _open_macro_file_dialog(self):
        default_dir = os.getcwd()
        path = filedialog.askopenfilename(
            initialdir=default_dir,
            filetypes=[("Shohoj Macro Files", "*.shj"), ("All Files", "*.*")],
        )
        if path:
            self._load_macro_from_path(path)

    def _open_settings(self):
        def on_save(s):
            self.settings = s
            self.player.humanizer_enabled = s["humanizer_enabled"]
            self.player.bio_rhythm_enabled = s["bio_rhythm_enabled"]
            self.player.block_physical_input = s["block_physical_input"]
            self.hotkeys.update_hotkeys(s["record_hotkey"], s["play_hotkey"], s["stop_hotkey"])
            self.recorder.set_ignored_keys([s["record_hotkey"], s["play_hotkey"], s["stop_hotkey"]])
            self.log_panel.log("Settings updated successfully.", "SUCCESS")

        SettingsDialog(self, self.settings, on_save)

    def _open_wizard(self):
        def on_wizard_complete(events):
            self.timeline.set_events(events)
            self.trajectory_canvas.update_trajectory(events)
            self.log_panel.log(f"AI Co-Pilot generated {len(events)} steps.", "SUCCESS")
            
        # Needs orchestrator's cdp_bridge, nst_controller, and ai client
        AITrainingWizard(self, self.orchestrator.cdp, self.player.nst_controller, self.orchestrator.ai, on_wizard_complete)

    def _open_export(self):
        events = self.timeline.get_events()
        if not events:
            messagebox.showwarning("Empty", "No actions to export.")
            return

        def on_fmt(fmt):
            ext = ".py" if fmt == "python" else ".ahk"
            path = filedialog.asksaveasfilename(
                defaultextension=ext,
                filetypes=[(f"{fmt.upper()} Script", f"*{ext}")],
            )
            if path:
                if fmt == "python":
                    MacroExporter.export_to_python_script(events, path)
                else:
                    MacroExporter.export_to_ahk_script(events, path)
                self.log_panel.log(f"Exported script to '{path}'", "SUCCESS")

        ExportDialog(self, on_fmt)

    def _on_close(self):
        self._stop_all()
        if hasattr(self, 'orchestrator'):
            try:
                self.orchestrator.stop()
            except Exception:
                pass
        if self.hud_window and self.hud_window.winfo_exists():
            try:
                self.hud_window.destroy()
            except Exception:
                pass
        self.hotkeys.stop()
        self.browser_bridge.stop()
        self.destroy()
