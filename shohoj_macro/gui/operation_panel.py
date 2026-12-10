import os
from tkinter import filedialog, messagebox
import customtkinter as ctk
from shohoj_macro.gui.glass_theme import GlassTheme, GlassButton
from shohoj_macro.ai.orchestrator import OperationOrchestrator
from shohoj_macro.core.settings_manager import SettingsManager


import os
from tkinter import filedialog, messagebox
import customtkinter as ctk
from shohoj_macro.gui.glass_theme import GlassTheme, GlassCard, GlassButton, GlassTooltip
from shohoj_macro.gui.icon_manager import IconManager
from shohoj_macro.ai.orchestrator import OperationOrchestrator
from shohoj_macro.core.settings_manager import SettingsManager
from shohoj_macro.core.csv_engine import CSVDataEngine
from shohoj_macro.core.storage import MacroStorage


class OperationStudioPanel(ctk.CTkFrame):
    """
    Enterprise Top Control Bar for configuring, monitoring, and launching operations.
    Follows modern multi-column enterprise layout (AdsPower / NSTBrowser design).
    """

    def __init__(
        self,
        master,
        orchestrator: OperationOrchestrator,
        log_panel=None,
        csv_engine: CSVDataEngine = None,
        on_csv_dataset_changed=None,
        show_settings_callback=None,
        on_switch_to_builder=None,
        on_inspect_browser=None,
        on_toggle_logs=None,
        **kwargs,
    ):
        super().__init__(master, fg_color="transparent", **kwargs)
        self.orchestrator = orchestrator
        self.csv_engine = csv_engine
        self.on_dataset_changed = on_csv_dataset_changed
        self.settings_mgr = SettingsManager()
        self.log_panel = log_panel
        self.show_settings_callback = show_settings_callback
        self.on_switch_to_builder = on_switch_to_builder
        self.on_inspect_browser = on_inspect_browser
        self.on_toggle_logs = on_toggle_logs

        self.orchestrator.on_log = self._on_log
        self.orchestrator.on_supervised_intercept = self._show_intercept_popup
        self.selected_macro_path = ""
        self.detected_macro_steps = 0
        self.on_range_changed = None
        self.on_filter_changed = None
        self._current_row_filter = "All Rows"

        self._build_ui()

    def _build_ui(self):
        card_toolbar = GlassCard(
            self,
            fg_color=GlassTheme.CARD_BG,
            border_color=GlassTheme.CARD_BORDER,
            border_width=1,
            corner_radius=8,
        )
        card_toolbar.pack(fill="x", pady=(0, 4))

        # ==========================================
        # ROW 1: PRIMARY ACTION & CONTROL DECK (Placed at bottom of toolbar, above table)
        # ==========================================
        row1 = ctk.CTkFrame(card_toolbar, fg_color="transparent")
        row1.pack(fill="x", padx=10, pady=(4, 8))

        # --- LEFT CONTROLS GROUP ---
        left_group = ctk.CTkFrame(row1, fg_color="transparent")
        left_group.pack(side="left")

        # Mark 1: Primary Action Button (Next / Mark Done & Next F9)
        self.btn_resume = ctk.CTkButton(
            left_group,
            text="Next",
            width=84,
            height=32,
            corner_radius=8,
            fg_color=GlassTheme.ACCENT_PRIMARY,
            hover_color=GlassTheme.CARD_BG_HOVER,
            text_color="#FFFFFF",
            font=ctk.CTkFont(family=GlassTheme.FONT_FAMILY, size=12, weight="bold"),
            command=self._on_primary_action,
        )
        self.btn_resume.pack(side="left", padx=(0, 3))
        self.btn_start = self.btn_resume  # Unified dynamic alias
        self.btn_next_step = self.btn_resume  # Step alias for compatibility
        GlassTooltip(self.btn_resume, "Start automated execution or advance semi-automated step (F9)")

        # Mark 2: Stop Button (Transparent with Red Border, No Icon)
        self.btn_stop = ctk.CTkButton(
            left_group,
            text="Stop",
            width=64,
            height=32,
            corner_radius=8,
            fg_color="transparent",
            hover_color=GlassTheme.BG_DANGER_SUBTLE,
            text_color=GlassTheme.TEXT_DANGER,
            border_width=1,
            border_color=GlassTheme.ACCENT_RED,
            font=ctk.CTkFont(family=GlassTheme.FONT_FAMILY, size=12, weight="bold"),
            state="disabled",
            command=self.stop_op,
        )
        self.btn_stop.pack(side="left", padx=2)
        GlassTooltip(self.btn_stop, "Halt and terminate active background execution")

        # Mark 3: Record Macro Button (Transparent with Green Border, No Icon)
        self.btn_record_new = ctk.CTkButton(
            left_group,
            text="Record",
            width=72,
            height=32,
            corner_radius=8,
            fg_color="transparent",
            hover_color=GlassTheme.BG_SUCCESS_SUBTLE,
            text_color=GlassTheme.ACCENT_EMERALD,
            border_width=1,
            border_color=GlassTheme.ACCENT_EMERALD,
            font=ctk.CTkFont(family=GlassTheme.FONT_FAMILY, size=12, weight="bold"),
            command=self._switch_to_builder,
        )
        self.btn_record_new.pack(side="left", padx=2)
        GlassTooltip(self.btn_record_new, "Switch to Builder Studio to record new macro steps")

        # Mark 4: Import CSV Button (Icon-Only)
        self.btn_import_csv = ctk.CTkButton(
            left_group,
            text="",
            image=IconManager.get_icon("open", color=GlassTheme.ACCENT_EMERALD, size=(15, 15)),
            width=34,
            height=32,
            corner_radius=8,
            fg_color=GlassTheme.CARD_BG_SECONDARY,
            hover_color=GlassTheme.CARD_BG_HOVER,
            border_width=1,
            border_color=GlassTheme.CARD_BORDER,
            command=self._load_csv_file,
        )
        self.btn_import_csv.pack(side="left", padx=2)
        GlassTooltip(self.btn_import_csv, "Import CSV / Excel Dataset")

        # Mark 5: Import .shj Button (Icon-Only)
        self.btn_load_macro = ctk.CTkButton(
            left_group,
            text="",
            image=IconManager.get_icon("export", color=GlassTheme.ACCENT_BLUE, size=(15, 15)),
            width=34,
            height=32,
            corner_radius=8,
            fg_color=GlassTheme.CARD_BG_SECONDARY,
            hover_color=GlassTheme.CARD_BG_HOVER,
            border_width=1,
            border_color=GlassTheme.CARD_BORDER,
            command=self._load_macro,
        )
        self.btn_load_macro.pack(side="left", padx=2)
        GlassTooltip(self.btn_load_macro, "Import .shj Macro Template")

        # Mark 6: 3-dot Button [...]
        self.btn_more_options = ctk.CTkButton(
            left_group,
            text="•••",
            width=34,
            height=32,
            corner_radius=8,
            fg_color=GlassTheme.CARD_BG_SECONDARY,
            hover_color=GlassTheme.CARD_BG_HOVER,
            text_color=GlassTheme.TEXT_SECONDARY,
            border_width=1,
            border_color=GlassTheme.CARD_BORDER,
            font=ctk.CTkFont(family=GlassTheme.FONT_FAMILY, size=12, weight="bold"),
            command=self._show_options_modal,
        )
        self.btn_more_options.pack(side="left", padx=(2, 4))
        GlassTooltip(self.btn_more_options, "More Rules & Settings (Confirmation Word, Semi-Auto, Auto-Launch)")

        # Status Badge
        self.status_badge = ctk.CTkLabel(
            left_group,
            text="● IDLE",
            font=ctk.CTkFont(family=GlassTheme.FONT_FAMILY, size=12, weight="bold"),
            fg_color=GlassTheme.CARD_BG_SECONDARY,
            text_color=GlassTheme.TEXT_MUTED,
            corner_radius=8,
            padx=8,
            pady=4,
        )
        self.status_badge.pack(side="left", padx=(2, 4))

        # --- RIGHT CONTROLS GROUP ---
        right_group = ctk.CTkFrame(row1, fg_color="transparent")
        right_group.pack(side="right")

        # Point 8: Target URL (Icon-Only -> Click to open text input + Save)
        self.btn_target_url = ctk.CTkButton(
            right_group,
            text="",
            image=IconManager.get_icon("link", color=GlassTheme.ACCENT_CYAN, size=(15, 15)),
            width=34,
            height=32,
            corner_radius=8,
            fg_color=GlassTheme.CARD_BG_SECONDARY,
            hover_color=GlassTheme.CARD_BG_HOVER,
            border_width=1,
            border_color=GlassTheme.CARD_BORDER,
            command=self._show_url_modal,
        )
        self.btn_target_url.pack(side="left", padx=(0, 4))
        self._url_tooltip = GlassTooltip(self.btn_target_url, "Target URL: (Active Window) — Click to set URL")

        # Point 8: Move to Next Row Dropdown (Completion Action)
        self.opt_completion_action = ctk.CTkOptionMenu(
            right_group,
            values=["➡️ Move to Next Row", "🔄 Repeat Same Row", "⏸️ Pause Before Next Row"],
            width=165,
            height=32,
            corner_radius=8,
            fg_color=GlassTheme.CARD_BG_SECONDARY,
            button_color=GlassTheme.CARD_BG_ELEVATED,
            button_hover_color=GlassTheme.CARD_BG_HOVER,
            text_color=GlassTheme.TEXT_PRIMARY,
            dropdown_fg_color=GlassTheme.CARD_BG_SECONDARY,
            dropdown_hover_color=GlassTheme.CARD_BG_HOVER,
            dropdown_text_color=GlassTheme.TEXT_PRIMARY,
            font=ctk.CTkFont(family=GlassTheme.FONT_FAMILY, size=12),
        )
        self.opt_completion_action.set("➡️ Move to Next Row")
        self.opt_completion_action.pack(side="left", padx=(0, 6))
        GlassTooltip(self.opt_completion_action, "Action to perform after a dataset row is confirmed")

        # Mark 7: Divided Row Range Deck [ ❮ ] [ Start ] [ ❯ Next ] | to [ End ]
        range_card = ctk.CTkFrame(
            right_group,
            fg_color=GlassTheme.CARD_BG_SECONDARY,
            border_color=GlassTheme.CARD_BORDER,
            border_width=1,
            corner_radius=8,
            height=32,
        )
        range_card.pack(side="left")

        self.btn_prev_row = ctk.CTkButton(
            range_card,
            text="❮",
            width=26,
            height=28,
            corner_radius=12,
            fg_color="transparent",
            hover_color=GlassTheme.CARD_BG_HOVER,
            text_color=GlassTheme.TEXT_SECONDARY,
            font=ctk.CTkFont(family=GlassTheme.FONT_FAMILY, size=12, weight="bold"),
            command=self._step_prev_row,
        )
        self.btn_prev_row.pack(side="left", padx=(2, 1))

        ctk.CTkLabel(
            range_card,
            text="Row",
            font=ctk.CTkFont(family=GlassTheme.FONT_FAMILY, size=12, weight="bold"),
            text_color=GlassTheme.TEXT_SECONDARY,
        ).pack(side="left", padx=2)

        self.entry_start_row = ctk.CTkEntry(
            range_card,
            width=46,
            height=26,
            corner_radius=12,
            fg_color=GlassTheme.CARD_BG,
            border_width=0,
            font=ctk.CTkFont(family=GlassTheme.FONT_FAMILY, size=12, weight="bold"),
            justify="center",
        )
        self.entry_start_row.pack(side="left", padx=2)
        self.entry_start_row.insert(0, "1")

        self.btn_next_row = ctk.CTkButton(
            range_card,
            text="❯ Next",
            width=54,
            height=26,
            corner_radius=12,
            fg_color=GlassTheme.CARD_BG_HOVER,
            hover_color=GlassTheme.CARD_BG_ELEVATED,
            text_color=GlassTheme.ACCENT_CYAN,
            font=ctk.CTkFont(family=GlassTheme.FONT_FAMILY, size=12, weight="bold"),
            command=self._step_next_row,
        )
        self.btn_next_row.pack(side="left", padx=2)

        # Divider inside range box
        ctk.CTkFrame(range_card, width=1, height=18, fg_color=GlassTheme.CARD_BORDER).pack(side="left", padx=4)

        ctk.CTkLabel(
            range_card,
            text="to",
            font=ctk.CTkFont(family=GlassTheme.FONT_FAMILY, size=12),
            text_color=GlassTheme.TEXT_MUTED,
        ).pack(side="left", padx=2)

        self.entry_end_row = ctk.CTkEntry(
            range_card,
            width=52,
            height=26,
            corner_radius=12,
            fg_color=GlassTheme.CARD_BG,
            border_width=0,
            font=ctk.CTkFont(family=GlassTheme.FONT_FAMILY, size=12, weight="bold"),
            justify="center",
        )
        self.entry_end_row.pack(side="left", padx=(2, 4))
        self.entry_end_row.insert(0, "9999")

        self.entry_start_row.bind("<KeyRelease>", self._on_range_entry_changed)
        self.entry_end_row.bind("<KeyRelease>", self._on_range_entry_changed)
        self.entry_start_row.bind("<FocusOut>", self._on_range_entry_changed)
        self.entry_end_row.bind("<FocusOut>", self._on_range_entry_changed)

        # Row Filter Icon Button (Right side of Row Start/End deck)
        self.btn_row_filter = ctk.CTkButton(
            right_group,
            text="",
            image=IconManager.get_icon("filter", color=GlassTheme.TEXT_SECONDARY, size=(16, 16)),
            width=32,
            height=32,
            corner_radius=8,
            fg_color=GlassTheme.CARD_BG_SECONDARY,
            hover_color=GlassTheme.CARD_BG_HOVER,
            border_width=1,
            border_color=GlassTheme.CARD_BORDER,
            command=self._show_row_filter_menu,
        )
        self.btn_row_filter.pack(side="left", padx=(4, 0))
        self._filter_tooltip = GlassTooltip(self.btn_row_filter, "Filter Rows: All Rows")

        # ==========================================
        # ROW 2: TOP RIBBON BAR (FAST FILL, VELOCITY, PROFILES, DATASET, BROWSER)
        # Clean borderless groups separated by 1px hairline dividers (no scrollbar slab)
        # ==========================================
        row2 = ctk.CTkFrame(
            card_toolbar,
            height=38,
            corner_radius=10,
            fg_color=GlassTheme.SURFACE_BASE,
        )
        row2.pack(fill="x", padx=0, pady=0, before=row1)
        ctk.CTkFrame(card_toolbar, height=1, fg_color=GlassTheme.CARD_BORDER).pack(fill="x", padx=0, pady=(0, 4), before=row1)

        r2_inner = ctk.CTkFrame(row2, fg_color="transparent")
        r2_inner.pack(fill="x", padx=10, pady=5)

        def _v_sep(parent):
            ctk.CTkFrame(parent, width=1, height=18, fg_color=GlassTheme.CARD_BORDER).pack(side="left", padx=8)

        # 1. Fast Fill Switch
        self.switch_fast_fill = ctk.CTkSwitch(
            r2_inner,
            text="⚡ Fast Fill",
            font=ctk.CTkFont(family=GlassTheme.FONT_FAMILY, size=12, weight="bold"),
            progress_color=GlassTheme.ACCENT_CYAN,
            text_color=GlassTheme.ACCENT_CYAN,
            corner_radius=12,
            switch_width=34,
            switch_height=18,
        )
        self.switch_fast_fill.pack(side="left", padx=(0, 2))
        self.switch_fast_fill.select()
        GlassTooltip(self.switch_fast_fill, "Fast Fill Mode (~2s) — Direct DOM injection")

        _v_sep(r2_inner)

        # 2. Fill Velocity (Horizontal Segmented Control)
        chip_vel = ctk.CTkFrame(r2_inner, fg_color="transparent")
        chip_vel.pack(side="left")
        ctk.CTkLabel(
            chip_vel,
            text="Velocity",
            font=ctk.CTkFont(family=GlassTheme.FONT_FAMILY, size=12, weight="bold"),
            text_color=GlassTheme.TEXT_MUTED,
        ).pack(side="left", padx=(0, 6))

        is_light = GlassTheme.CURRENT_THEME == "light"
        seg_fg = GlassTheme.CARD_BG_SECONDARY if is_light else GlassTheme.CARD_BG
        seg_sel = "#BFDBFE" if is_light else GlassTheme.ACCENT_PRIMARY
        seg_sel_hover = "#93C5FD" if is_light else GlassTheme.ACCENT_BLUE

        self.opt_speed = ctk.CTkSegmentedButton(
            chip_vel,
            values=["1s", "2s", "4s", "8s", "80s"],
            height=24,
            corner_radius=8,
            fg_color=seg_fg,
            selected_color=seg_sel,
            selected_hover_color=seg_sel_hover,
            unselected_color=seg_fg,
            unselected_hover_color=GlassTheme.CARD_BG_HOVER,
            text_color=GlassTheme.TEXT_PRIMARY,
            font=ctk.CTkFont(family=GlassTheme.FONT_FAMILY, size=12, weight="bold"),
        )
        self.opt_speed.set("2s")
        self.opt_speed.pack(side="left")
        GlassTooltip(chip_vel, "Fill Velocity: 1s (Instant), 2s (Turbo), 4s (Optimal), 8s (Normal), 80s (Stealth)")

        _v_sep(r2_inner)

        # 3. Parallel Profiles (Horizontal Segmented Control)
        chip_prof = ctk.CTkFrame(r2_inner, fg_color="transparent")
        chip_prof.pack(side="left")
        ctk.CTkLabel(
            chip_prof,
            text="Profiles",
            font=ctk.CTkFont(family=GlassTheme.FONT_FAMILY, size=12, weight="bold"),
            text_color=GlassTheme.TEXT_MUTED,
        ).pack(side="left", padx=(0, 6))

        saved_concurrency = str(self.settings_mgr.get("orchestrator", "concurrency", 1))
        prof_values = ["1", "2", "3", "4", "5", "8", "10"]
        default_concurrency_label = saved_concurrency if saved_concurrency in prof_values else "1"

        self.opt_concurrency = ctk.CTkSegmentedButton(
            chip_prof,
            values=prof_values,
            height=24,
            corner_radius=8,
            fg_color=seg_fg,
            selected_color=seg_sel,
            selected_hover_color=seg_sel_hover,
            unselected_color=seg_fg,
            unselected_hover_color=GlassTheme.CARD_BG_HOVER,
            text_color=GlassTheme.TEXT_PRIMARY,
            font=ctk.CTkFont(family=GlassTheme.FONT_FAMILY, size=12, weight="bold"),
            command=self._on_concurrency_changed,
        )
        self.opt_concurrency.set(default_concurrency_label)
        self.opt_concurrency.pack(side="left")
        GlassTooltip(chip_prof, "Parallel Profiles: Number of browser profiles to run simultaneously")

        # Right-aligned status & browser tools
        r2_right = ctk.CTkFrame(r2_inner, fg_color="transparent")
        r2_right.pack(side="right")

        # 4. CSV & Macro Badges (Modern Vector Icons)
        self.lbl_csv = ctk.CTkLabel(
            r2_right,
            text=" No CSV",
            image=IconManager.get_icon("table", color=GlassTheme.TEXT_MUTED, size=(12, 12)),
            compound="left",
            font=ctk.CTkFont(family=GlassTheme.FONT_FAMILY, size=12),
            text_color=GlassTheme.TEXT_MUTED,
        )
        self.lbl_csv.pack(side="left", padx=(0, 8))

        self.lbl_macro = ctk.CTkLabel(
            r2_right,
            text=" No Template",
            image=IconManager.get_icon("open", color=GlassTheme.TEXT_MUTED, size=(12, 12)),
            compound="left",
            font=ctk.CTkFont(family=GlassTheme.FONT_FAMILY, size=12),
            text_color=GlassTheme.TEXT_MUTED,
        )
        self.lbl_macro.pack(side="left", padx=(0, 2))

        self.btn_clear_macro = ctk.CTkButton(
            r2_right,
            text="✕",
            width=18,
            height=18,
            corner_radius=8,
            fg_color="transparent",
            hover_color=GlassTheme.BG_DANGER_SUBTLE,
            text_color=GlassTheme.TEXT_DANGER,
            font=ctk.CTkFont(size=12, weight="bold"),
            command=self._clear_macro,
        )

        _v_sep(r2_right)

        # 5. Browser Inspection & Status (Modern Vector Icon)
        self.btn_inspect_browser = ctk.CTkButton(
            r2_right,
            text=" Pick Element",
            image=IconManager.get_icon("globe", color=GlassTheme.ACCENT_CYAN, size=(12, 12)),
            compound="left",
            width=102,
            height=24,
            corner_radius=8,
            fg_color=GlassTheme.CARD_BG_SECONDARY,
            hover_color=GlassTheme.CARD_BG_HOVER,
            text_color=GlassTheme.TEXT_PRIMARY,
            border_width=1,
            border_color=GlassTheme.CARD_BORDER,
            font=ctk.CTkFont(family=GlassTheme.FONT_FAMILY, size=12, weight="bold"),
            command=self._on_inspect_browser,
        )
        self.btn_inspect_browser.pack(side="left", padx=(0, 6))

        self.lbl_browser_status = ctk.CTkLabel(
            r2_right,
            text="⚪ Offline",
            font=ctk.CTkFont(family=GlassTheme.FONT_FAMILY, size=12, weight="bold"),
            text_color=GlassTheme.TEXT_MUTED,
        )
        self.lbl_browser_status.pack(side="left")

        # ==========================================
        # HIDDEN / MODAL DATA HOLDERS (MARK 6 & URL)
        # ==========================================
        # Keep native widget instances alive in memory so orchestrator / tests can access them
        self.entry_url = ctk.CTkEntry(self, width=210)

        self.entry_confirmation_word = ctk.CTkEntry(self, width=100)
        self.entry_confirmation_word.insert(0, "Complete")

        self.switch_semi_automated = ctk.CTkSwitch(self, text="")
        self.switch_semi_automated.select()

        self.switch_auto_profile = ctk.CTkSwitch(self, text="")

        self.btn_test = ctk.CTkButton(self, text="Trial (1 Row)", command=self.test_run_op)

        # Restore state
        state = SettingsManager().config.get("state", {})
        if state.get("last_target_url"):
            self.entry_url.insert(0, state["last_target_url"])
        self._update_url_button_visual()
        if state.get("last_macro_path") and os.path.exists(state["last_macro_path"]):
            self.selected_macro_path = state["last_macro_path"]
            self._apply_macro_step_config(self.selected_macro_path)
            self.btn_clear_macro.pack(side="left", padx=(2, 0))

        if state.get("last_csv_path") and os.path.exists(state["last_csv_path"]) and self.csv_engine:
            try:
                self.csv_engine.load_file(state["last_csv_path"])
                self.on_csv_loaded(state["last_csv_path"])
            except Exception:
                pass

        self.entry_url.bind("<KeyRelease>", self._save_url_state)
        self.orchestrator.on_execution_state_change = self.set_execution_state

    def _on_primary_action(self):
        """Unified dynamic action: Starts macro or resumes semi-auto step."""
        if hasattr(self.orchestrator, 'is_waiting_manual_step') and self.orchestrator.is_waiting_manual_step():
            self.resume_done_op()
        elif hasattr(self.orchestrator, 'is_waiting_stage') and self.orchestrator.is_waiting_stage():
            self.next_step_op()
        elif hasattr(self.orchestrator, 'player') and hasattr(self.orchestrator.player, 'is_paused') and self.orchestrator.player.is_paused():
            self.orchestrator.player.resume()
        elif hasattr(self.orchestrator, 'is_running') and self.orchestrator.is_running:
            pass  # Already running
        else:
            self.start_op()

    def _show_options_modal(self):
        """Mark 6: Modern Enterprise Modal for Confirmation Word, Semi-Automated, and Auto-Launch."""
        modal = ctk.CTkToplevel(self)
        modal.title("Operation Settings & Rules")
        modal.geometry("450x355")
        modal.resizable(False, False)
        modal.configure(fg_color=GlassTheme.BG_DARK)
        modal.transient(self.winfo_toplevel())
        modal.grab_set()

        # Center on parent
        try:
            root = self.winfo_toplevel()
            x = root.winfo_x() + (root.winfo_width() // 2) - 225
            y = root.winfo_y() + (root.winfo_height() // 2) - 177
            modal.geometry(f"450x355+{x}+{y}")
        except Exception:
            pass

        card = GlassCard(
            modal,
            fg_color=GlassTheme.CARD_BG,
            border_color=GlassTheme.CARD_BORDER,
            border_width=1,
            corner_radius=12,
        )
        card.pack(fill="both", expand=True, padx=8, pady=8)

        # Header
        header = ctk.CTkFrame(card, fg_color=GlassTheme.SURFACE_BASE, corner_radius=10)
        header.pack(fill="x")
        ctk.CTkLabel(
            header,
            text="⚙️ Operation Settings & Rules",
            font=ctk.CTkFont(family=GlassTheme.FONT_FAMILY, size=13, weight="bold"),
            text_color=GlassTheme.TEXT_PRIMARY,
        ).pack(anchor="w", padx=14, pady=(10, 0))
        ctk.CTkLabel(
            header,
            text="Configure row confirmation, manual checkpoints, and profile launch",
            font=ctk.CTkFont(family=GlassTheme.FONT_FAMILY, size=12),
            text_color=GlassTheme.TEXT_MUTED,
        ).pack(anchor="w", padx=14, pady=(0, 10))
        ctk.CTkFrame(card, height=1, fg_color=GlassTheme.CARD_BORDER).pack(fill="x")

        body = ctk.CTkFrame(card, fg_color="transparent")
        body.pack(fill="both", expand=True, padx=14, pady=12)

        def _setting_row(title: str, subtitle: str):
            row = ctk.CTkFrame(
                body,
                fg_color=GlassTheme.CARD_BG_SECONDARY,
                border_color=GlassTheme.CARD_BORDER,
                border_width=1,
                corner_radius=8,
            )
            row.pack(fill="x", pady=(0, 8))
            left = ctk.CTkFrame(row, fg_color="transparent")
            left.pack(side="left", fill="x", expand=True, padx=12, pady=8)
            ctk.CTkLabel(
                left,
                text=title,
                font=ctk.CTkFont(family=GlassTheme.FONT_FAMILY, size=12, weight="bold"),
                text_color=GlassTheme.TEXT_PRIMARY,
                anchor="w",
            ).pack(fill="x")
            ctk.CTkLabel(
                left,
                text=subtitle,
                font=ctk.CTkFont(family=GlassTheme.FONT_FAMILY, size=12),
                text_color=GlassTheme.TEXT_MUTED,
                anchor="w",
            ).pack(fill="x")
            return row

        # Row 1: Confirmation Word
        row_conf = _setting_row("Confirmation Word", "Text stamped on completed rows in CSV")
        entry_conf = ctk.CTkEntry(
            row_conf,
            width=145,
            height=30,
            corner_radius=8,
            fg_color=GlassTheme.CARD_BG,
            border_color=GlassTheme.CARD_BORDER_LIGHT,
            border_width=1,
            text_color=GlassTheme.TEXT_PRIMARY,
            font=ctk.CTkFont(family=GlassTheme.FONT_FAMILY, size=12, weight="bold"),
        )
        entry_conf.insert(0, self.entry_confirmation_word.get().strip() or "Complete")
        entry_conf.pack(side="right", padx=12, pady=8)

        # Row 2: Semi-Automated Mode
        row_semi = _setting_row("Semi-Automated Mode", "Pause after each row for manual QR / check")
        switch_semi = ctk.CTkSwitch(
            row_semi,
            text="",
            width=42,
            progress_color=GlassTheme.ACCENT_CYAN,
            corner_radius=12,
            switch_width=38,
            switch_height=20,
        )
        if self.switch_semi_automated.get():
            switch_semi.select()
        else:
            switch_semi.deselect()
        switch_semi.pack(side="right", padx=12)

        # Row 3: Auto-Launch NST Profiles
        row_auto = _setting_row("Auto-Launch NST Profiles", "Automatically open NSTBrowser profiles per row")
        switch_auto = ctk.CTkSwitch(
            row_auto,
            text="",
            width=42,
            progress_color=GlassTheme.ACCENT_BLUE,
            corner_radius=12,
            switch_width=38,
            switch_height=20,
        )
        if self.switch_auto_profile.get():
            switch_auto.select()
        else:
            switch_auto.deselect()
        switch_auto.pack(side="right", padx=12)

        def save_and_close(event=None):
            self.entry_confirmation_word.delete(0, "end")
            self.entry_confirmation_word.insert(0, entry_conf.get().strip() or "Complete")
            if switch_semi.get():
                self.switch_semi_automated.select()
            else:
                self.switch_semi_automated.deselect()
            if switch_auto.get():
                self.switch_auto_profile.select()
            else:
                self.switch_auto_profile.deselect()
            modal.destroy()

        entry_conf.bind("<Return>", save_and_close)
        modal.bind("<Escape>", lambda e: modal.destroy())

        # Footer Bar
        ctk.CTkFrame(card, height=1, fg_color=GlassTheme.CARD_BORDER).pack(fill="x")
        footer = ctk.CTkFrame(card, fg_color=GlassTheme.SURFACE_BASE, corner_radius=10)
        footer.pack(fill="x", side="bottom")

        btn_trial = ctk.CTkButton(
            footer,
            text="⚡ Run Trial (1 Row)",
            width=155,
            height=32,
            corner_radius=10,
            fg_color=GlassTheme.CARD_BG_SECONDARY,
            hover_color=GlassTheme.CARD_BG_HOVER,
            text_color=GlassTheme.TEXT_PRIMARY,
            border_width=1,
            border_color=GlassTheme.CARD_BORDER,
            font=ctk.CTkFont(family=GlassTheme.FONT_FAMILY, size=12, weight="bold"),
            command=lambda: (save_and_close(), self.test_run_op()),
        )
        btn_trial.pack(side="left", padx=14, pady=10)

        btn_done = ctk.CTkButton(
            footer,
            text="✓ Save & Close",
            width=155,
            height=32,
            corner_radius=10,
            fg_color=GlassTheme.ACCENT_PRIMARY,
            hover_color=GlassTheme.ACCENT_BLUE,
            text_color="#FFFFFF",
            font=ctk.CTkFont(family=GlassTheme.FONT_FAMILY, size=12, weight="bold"),
            command=save_and_close,
        )
        btn_done.pack(side="right", padx=14, pady=10)

    def _load_csv_file(self):
        """Mark 4: Prompts file dialog to load CSV / Excel dataset."""
        path = filedialog.askopenfilename(
            filetypes=[("CSV / Excel Files", "*.csv;*.xlsx;*.txt"), ("CSV Files", "*.csv"), ("All Files", "*.*")]
        )
        if not path:
            return

        if self.csv_engine:
            success, msg = self.csv_engine.load_file(path)
            if success:
                try:
                    sm = SettingsManager()
                    sm.set("state", "last_csv_path", path)
                except Exception:
                    pass
                self.on_csv_loaded(path)
                if self.on_dataset_changed:
                    self.on_dataset_changed()
                if self.log_panel:
                    self.log_panel.log(f"Imported CSV dataset: {os.path.basename(path)} ({self.csv_engine.get_row_count()} rows)", "SUCCESS")
            else:
                messagebox.showerror("CSV Load Error", msg)

    @staticmethod
    def _short_name(name: str, max_len: int = 16) -> str:
        return name if len(name) <= max_len else name[: max_len - 2] + ".."

    def _show_row_filter_menu(self):
        import tkinter as tk
        menu = tk.Menu(
            self,
            tearoff=0,
            bg=GlassTheme.CARD_BG_SECONDARY,
            fg=GlassTheme.TEXT_PRIMARY,
            activebackground=GlassTheme.ACCENT_PRIMARY,
            activeforeground="#FFFFFF",
            bd=1,
            relief="solid",
            font=(GlassTheme.FONT_FAMILY, 10),
        )
        for choice in ("All Rows", "Pending Only", "Completed Only"):
            prefix = "✓ " if self._current_row_filter == choice else "   "
            menu.add_command(
                label=f"{prefix}{choice}",
                command=lambda c=choice: self._set_row_filter(c),
            )
        try:
            x = self.btn_row_filter.winfo_rootx()
            y = self.btn_row_filter.winfo_rooty() + self.btn_row_filter.winfo_height() + 2
            menu.tk_popup(x, y)
        finally:
            menu.grab_release()

    def _set_row_filter(self, choice: str):
        self._current_row_filter = choice
        is_filtered = choice != "All Rows"
        if hasattr(self, "btn_row_filter"):
            self.btn_row_filter.configure(
                border_color=GlassTheme.ACCENT_CYAN if is_filtered else GlassTheme.CARD_BORDER,
                image=IconManager.get_icon(
                    "filter",
                    color=GlassTheme.ACCENT_CYAN if is_filtered else GlassTheme.TEXT_SECONDARY,
                    size=(16, 16),
                ),
            )
        if hasattr(self, "_filter_tooltip"):
            self._filter_tooltip.text = f"Filter Rows: {choice}"
        if self.on_filter_changed:
            self.on_filter_changed(choice)

    def _update_url_button_visual(self):
        if not hasattr(self, "btn_target_url"):
            return
        url = self.entry_url.get().strip() if hasattr(self, "entry_url") else ""
        if url:
            self.btn_target_url.configure(
                border_color=GlassTheme.ACCENT_CYAN,
                fg_color=GlassTheme.CARD_BG_HOVER,
            )
            if hasattr(self, "_url_tooltip"):
                self._url_tooltip.text = f"Target URL: {url}\n(Click to edit)"
        else:
            self.btn_target_url.configure(
                border_color=GlassTheme.CARD_BORDER,
                fg_color=GlassTheme.CARD_BG_SECONDARY,
            )
            if hasattr(self, "_url_tooltip"):
                self._url_tooltip.text = "Target URL: (Active Window) — Click to set URL"

    def _show_url_modal(self):
        """Point 8: Opens a sleek modal dialog to enter and save Target URL."""
        modal = ctk.CTkToplevel(self)
        modal.title("Target URL")
        modal.geometry("440x185")
        modal.resizable(False, False)
        modal.configure(fg_color=GlassTheme.BG_DARK)
        modal.transient(self.winfo_toplevel())
        modal.grab_set()

        # Center on parent
        try:
            root = self.winfo_toplevel()
            x = root.winfo_x() + (root.winfo_width() // 2) - 220
            y = root.winfo_y() + (root.winfo_height() // 2) - 92
            modal.geometry(f"440x185+{x}+{y}")
        except Exception:
            pass

        card = ctk.CTkFrame(
            modal,
            fg_color=GlassTheme.CARD_BG,
            border_color=GlassTheme.CARD_BORDER,
            border_width=1,
            corner_radius=12,
        )
        card.pack(fill="both", expand=True, padx=10, pady=10)

        ctk.CTkLabel(
            card,
            text="🌐 Target URL",
            font=ctk.CTkFont(family=GlassTheme.FONT_FAMILY, size=13, weight="bold"),
            text_color=GlassTheme.ACCENT_CYAN,
        ).pack(anchor="w", padx=14, pady=(12, 2))

        ctk.CTkLabel(
            card,
            text="Webpage URL to navigate / attach during execution (leave blank for active window)",
            font=ctk.CTkFont(family=GlassTheme.FONT_FAMILY, size=12),
            text_color=GlassTheme.TEXT_MUTED,
        ).pack(anchor="w", padx=14, pady=(0, 8))

        entry_modal_url = ctk.CTkEntry(
            card,
            placeholder_text="https://...",
            height=32,
            corner_radius=12,
            fg_color=GlassTheme.CARD_BG_SECONDARY,
            border_color=GlassTheme.CARD_BORDER,
            border_width=1,
            text_color=GlassTheme.TEXT_PRIMARY,
            font=ctk.CTkFont(family=GlassTheme.FONT_FAMILY, size=12),
        )
        entry_modal_url.pack(fill="x", padx=14, pady=(0, 12))
        entry_modal_url.insert(0, self.entry_url.get())
        entry_modal_url.focus_set()
        modal.bind("<Escape>", lambda e: modal.destroy())

        btn_row = ctk.CTkFrame(card, fg_color="transparent")
        btn_row.pack(fill="x", padx=14, pady=(0, 12))

        def save_and_close(event=None):
            val = entry_modal_url.get().strip()
            self.entry_url.delete(0, "end")
            if val:
                self.entry_url.insert(0, val)
            self._save_url_state()
            self._update_url_button_visual()
            modal.destroy()

        def clear_and_save():
            entry_modal_url.delete(0, "end")
            save_and_close()

        entry_modal_url.bind("<Return>", save_and_close)

        ctk.CTkButton(
            btn_row,
            text="Clear",
            width=80,
            height=30,
            corner_radius=8,
            fg_color=GlassTheme.CARD_BG_SECONDARY,
            hover_color=GlassTheme.BG_DANGER_SUBTLE,
            text_color=GlassTheme.TEXT_DANGER,
            border_width=1,
            border_color=GlassTheme.CARD_BORDER,
            font=ctk.CTkFont(family=GlassTheme.FONT_FAMILY, size=12, weight="bold"),
            command=clear_and_save,
        ).pack(side="left")

        ctk.CTkButton(
            btn_row,
            text="✓ Save",
            width=110,
            height=30,
            corner_radius=8,
            fg_color=GlassTheme.ACCENT_PRIMARY,
            hover_color=GlassTheme.CARD_BG_HOVER,
            text_color="#FFFFFF",
            font=ctk.CTkFont(family=GlassTheme.FONT_FAMILY, size=12, weight="bold"),
            command=save_and_close,
        ).pack(side="right")

    def apply_theme(self):
        is_light = GlassTheme.CURRENT_THEME == "light"
        seg_fg = GlassTheme.CARD_BG_SECONDARY if is_light else GlassTheme.CARD_BG
        seg_sel = "#BFDBFE" if is_light else GlassTheme.ACCENT_PRIMARY
        seg_sel_hover = "#93C5FD" if is_light else GlassTheme.ACCENT_BLUE
        for seg in (getattr(self, "opt_speed", None), getattr(self, "opt_concurrency", None)):
            if seg:
                seg.configure(
                    fg_color=seg_fg,
                    selected_color=seg_sel,
                    selected_hover_color=seg_sel_hover,
                    unselected_color=seg_fg,
                    unselected_hover_color=GlassTheme.CARD_BG_HOVER,
                    text_color=GlassTheme.TEXT_PRIMARY,
                )
        if hasattr(self, "opt_completion_action"):
            self.opt_completion_action.configure(
                fg_color=GlassTheme.CARD_BG_SECONDARY,
                button_color=GlassTheme.CARD_BG_ELEVATED,
                button_hover_color=GlassTheme.CARD_BG_HOVER,
                text_color=GlassTheme.TEXT_PRIMARY,
                dropdown_fg_color=GlassTheme.CARD_BG_SECONDARY,
                dropdown_hover_color=GlassTheme.CARD_BG_HOVER,
                dropdown_text_color=GlassTheme.TEXT_PRIMARY,
            )
        if hasattr(self, "btn_stop"):
            self.btn_stop.configure(
                fg_color="transparent",
                hover_color=GlassTheme.BG_DANGER_SUBTLE,
                text_color=GlassTheme.TEXT_DANGER,
                border_color=GlassTheme.ACCENT_RED,
            )
        if hasattr(self, "btn_record_new"):
            self.btn_record_new.configure(
                fg_color="transparent",
                hover_color=GlassTheme.BG_SUCCESS_SUBTLE,
                text_color=GlassTheme.ACCENT_EMERALD,
                border_color=GlassTheme.ACCENT_EMERALD,
            )
        if hasattr(self, "btn_inspect_browser"):
            self.btn_inspect_browser.configure(
                fg_color=GlassTheme.CARD_BG_SECONDARY,
                hover_color=GlassTheme.CARD_BG_HOVER,
                text_color=GlassTheme.TEXT_PRIMARY,
                border_color=GlassTheme.CARD_BORDER,
                image=IconManager.get_icon("globe", color=GlassTheme.ACCENT_CYAN, size=(12, 12)),
            )
        if hasattr(self, "entry_start_row"):
            self.entry_start_row.configure(fg_color=GlassTheme.CARD_BG, text_color=GlassTheme.TEXT_PRIMARY)
        if hasattr(self, "entry_end_row"):
            self.entry_end_row.configure(fg_color=GlassTheme.CARD_BG, text_color=GlassTheme.TEXT_PRIMARY)
        if hasattr(self, "btn_prev_row"):
            self.btn_prev_row.configure(text_color=GlassTheme.TEXT_SECONDARY, hover_color=GlassTheme.CARD_BG_HOVER)
        if hasattr(self, "btn_next_row"):
            self.btn_next_row.configure(fg_color=GlassTheme.CARD_BG_HOVER, hover_color=GlassTheme.CARD_BG_ELEVATED)
        if hasattr(self, "status_badge"):
            self.status_badge.configure(fg_color=GlassTheme.CARD_BG_SECONDARY)
        self._update_url_button_visual()

    def _clear_csv(self):
        if self.csv_engine:
            self.csv_engine.clear()
        self.lbl_csv.configure(
            text=" No CSV",
            image=IconManager.get_icon("table", color=GlassTheme.TEXT_MUTED, size=(12, 12)),
            text_color=GlassTheme.TEXT_MUTED,
        )
        try:
            sm = SettingsManager()
            sm.set("state", "last_csv_path", "")
        except Exception:
            pass
        if self.on_dataset_changed:
            self.on_dataset_changed()

    def _on_inspect_browser(self):
        if self.on_inspect_browser:
            self.on_inspect_browser()

    def set_connected(self, connected: bool):
        if hasattr(self, 'lbl_browser_status'):
            if connected:
                self.lbl_browser_status.configure(text="🟢 Live", text_color=GlassTheme.ACCENT_EMERALD)
            else:
                self.lbl_browser_status.configure(text="⚪ Offline", text_color=GlassTheme.TEXT_MUTED)

    def _toggle_logs_drawer(self):
        if self.on_toggle_logs:
            self.on_toggle_logs()

    def _clear_macro(self):
        self.selected_macro_path = ""
        self.detected_macro_steps = 0
        if hasattr(self, 'orchestrator') and self.orchestrator:
            self.orchestrator.total_stages = 0
        self.lbl_macro.configure(
            text=" No Template",
            image=IconManager.get_icon("open", color=GlassTheme.TEXT_MUTED, size=(12, 12)),
            text_color=GlassTheme.TEXT_MUTED,
        )
        self.btn_clear_macro.pack_forget()
        SettingsManager().config.setdefault("state", {})["last_macro_path"] = ""
        SettingsManager().save()
        if self.log_panel:
            self.log_panel.log("Deselected / Cleared Macro Template.", "INFO")

    def on_csv_loaded(self, filepath: str):
        if not filepath:
            return
        filename = os.path.basename(filepath)
        total_rows = getattr(self.orchestrator.excel, 'get_row_count', lambda: 0)()
        if hasattr(self, 'lbl_csv'):
            short_c = self._short_name(filename, 14)
            rows_txt = f" ({total_rows})" if total_rows > 0 else ""
            self.lbl_csv.configure(
                text=f" {short_c}{rows_txt}",
                image=IconManager.get_icon("table", color=GlassTheme.ACCENT_EMERALD, size=(12, 12)),
                text_color=GlassTheme.ACCENT_EMERALD,
            )
        sm = SettingsManager()
        saved_row = sm.config.get("csv_states", {}).get(filename)
        if saved_row:
            self.entry_start_row.delete(0, "end")
            self.entry_start_row.insert(0, str(saved_row))
            if hasattr(self, 'log_panel') and self.log_panel:
                self.log_panel.log(f"Smart Memory: Set start row to {saved_row} for '{filename}'", "INFO")

        if total_rows > 0:
            self.entry_end_row.delete(0, "end")
            self.entry_end_row.insert(0, str(total_rows))
            self._on_range_entry_changed()


    def _save_url_state(self, event=None):
        SettingsManager().config.setdefault("state", {})["last_target_url"] = self.entry_url.get().strip()
        SettingsManager().save()

    def _apply_macro_step_config(self, path: str) -> int:
        """Inspects a .shj file, auto-sets the step count on orchestrator, and updates the macro badge."""
        name = os.path.basename(path)
        short_m = self._short_name(name, 16)
        steps = 1
        try:
            events, meta = MacroStorage.load_macro_from_file(path)
            steps = MacroStorage.detect_macro_steps(events, meta)
        except Exception:
            steps = 1

        self.detected_macro_steps = steps
        if hasattr(self, 'orchestrator') and self.orchestrator:
            self.orchestrator.total_stages = steps

        step_label = f"{steps} Step{'s' if steps > 1 else ''}"
        self.lbl_macro.configure(
            text=f" {short_m} ({step_label})",
            image=IconManager.get_icon("open", color=GlassTheme.ACCENT_CYAN, size=(12, 12)),
            text_color=GlassTheme.ACCENT_CYAN,
        )
        return steps

    def _load_macro(self):
        initial = os.getcwd()
        if self.selected_macro_path and os.path.exists(os.path.dirname(self.selected_macro_path)):
            initial = os.path.dirname(self.selected_macro_path)
        path = filedialog.askopenfilename(
            initialdir=initial,
            filetypes=[("Shohoj Macro Files", "*.shj"), ("All Files", "*.*")]
        )
        if path:
            self.selected_macro_path = path
            name = os.path.basename(path)
            steps = self._apply_macro_step_config(path)
            self.btn_clear_macro.pack(side="left", padx=(2, 0))
            if self.log_panel:
                self.log_panel.log(f"Loaded Macro for Operation: {name} (Auto-configured {steps} Step{'s' if steps > 1 else ''})", "INFO")
            SettingsManager().config.setdefault("state", {})["last_macro_path"] = path
            SettingsManager().save()

            # Sync with Builder timeline if parent app is available
            cur = self.master
            while cur:
                if hasattr(cur, '_load_macro_from_path'):
                    try:
                        cur._load_macro_from_path(path)
                    except Exception:
                        pass
                    break
                cur = getattr(cur, 'master', None)

    def _switch_to_builder(self):
        if self.on_switch_to_builder:
            self.on_switch_to_builder()
        else:
            cur = self.master
            while cur:
                if hasattr(cur, '_switch_mode'):
                    cur._switch_mode("builder")
                    break
                cur = getattr(cur, 'master', None)

    def set_execution_state(self, state: str, curr_row: int = 0, end_row: int = 0):
        """Thread-safe state machine updates for buttons and status badge."""
        def _update():
            cur_row_val = self.entry_start_row.get().strip() or "1"
            cur_stage = getattr(self.orchestrator, 'current_stage', 0) or 0
            tot_stages = getattr(self.orchestrator, 'total_stages', 0) or 0
            multi_stage = tot_stages > 1
            c = self._get_concurrency()
            batch_range = getattr(self.orchestrator, 'active_batch_range', None)

            if batch_range and batch_range[0] != batch_range[1]:
                row_label = f"Batch Rows {batch_range[0]}-{batch_range[1]}"
            elif curr_row > 0:
                if c > 1 and state not in ("FINISHED", "STOPPED", "IDLE"):
                    row_label = f"Batch Rows {curr_row}-{curr_row + c - 1}"
                else:
                    row_label = f"Row {curr_row}"
            else:
                if c > 1:
                    try:
                        s_i = int(cur_row_val)
                        row_label = f"Batch Rows {s_i}-{s_i + c - 1}"
                    except Exception:
                        row_label = f"Row {cur_row_val}"
                else:
                    row_label = f"Row {cur_row_val}"

            if state == "RUNNING":
                total_str = f" of {end_row}" if end_row > 0 else ""
                stage_str = f" - Step {cur_stage}/{tot_stages}" if multi_stage and cur_stage else ""
                self.status_badge.configure(
                    text=f"🟢 RUNNING - {row_label}{stage_str}",
                    fg_color="#123B22",
                    text_color=GlassTheme.ACCENT_EMERALD
                )
                self.btn_resume.configure(
                    text=f"⏳ Running...",
                    state="disabled",
                    fg_color="#1A2D40",
                    text_color="#64B5F6"
                )
                self.btn_stop.configure(
                    text="Stop",
                    state="normal",
                    fg_color=GlassTheme.ACCENT_RED,
                    text_color="#FFFFFF"
                )
                self.btn_test.configure(state="disabled")
            elif state in ("WAITING_STAGE", "WAITING_MANUAL"):
                if state == "WAITING_STAGE":
                    if curr_row > 0:
                        try:
                            self.entry_start_row.delete(0, "end")
                            self.entry_start_row.insert(0, str(curr_row))
                            self._on_range_entry_changed()
                        except Exception:
                            pass
                    self.status_badge.configure(
                        text=f"⏸️ READY - Step {cur_stage + 1}/{tot_stages}" if cur_stage < tot_stages else f"✅ {row_label} DONE",
                        fg_color="#10303A",
                        text_color=GlassTheme.ACCENT_CYAN
                    )
                else:
                    self.status_badge.configure(
                        text=f"🔔 WAITING FOR YOU - {row_label}",
                        fg_color="#3A2810",
                        text_color="#FFB300"
                    )
                self.btn_resume.configure(
                    text="Mark Done",
                    state="normal",
                    fg_color=GlassTheme.ACCENT_EMERALD,
                    text_color="#000000"
                )
                self.btn_stop.configure(
                    text="Stop",
                    state="normal",
                    fg_color=GlassTheme.ACCENT_RED,
                    text_color="#FFFFFF"
                )
                self.btn_test.configure(state="disabled")
            elif state == "STOPPED":
                self.status_badge.configure(
                    text="⏹ STOPPED",
                    fg_color="#3A181C",
                    text_color=GlassTheme.ACCENT_RED
                )
                self.btn_resume.configure(
                    text="Next",
                    state="normal",
                    fg_color=GlassTheme.ACCENT_PRIMARY,
                    text_color="#FFFFFF"
                )
                self.btn_stop.configure(
                    text="Stop",
                    state="disabled",
                    fg_color="transparent",
                    border_color=GlassTheme.ACCENT_RED,
                    text_color=GlassTheme.TEXT_DANGER
                )
                self.btn_test.configure(state="normal")
            elif state == "FINISHED":
                total_rows = self.orchestrator.excel.get_row_count() if self.orchestrator and self.orchestrator.excel else 9999
                step_advance = c if c > 1 else 1
                next_val = min(total_rows, curr_row + step_advance) if curr_row > 0 else 1
                if curr_row > 0 and curr_row < total_rows:
                    try:
                        self.entry_start_row.delete(0, "end")
                        self.entry_start_row.insert(0, str(next_val))
                        self._on_range_entry_changed()
                    except Exception:
                        pass

                self.status_badge.configure(
                    text=f"🎉 {row_label} COMPLETED" if curr_row > 0 else "🎉 COMPLETED",
                    fg_color="#143A22",
                    text_color=GlassTheme.ACCENT_EMERALD
                )
                self.btn_resume.configure(
                    text="Next",
                    state="normal",
                    fg_color=GlassTheme.ACCENT_PRIMARY,
                    text_color="#FFFFFF"
                )
                self.btn_stop.configure(
                    text="Stop",
                    state="disabled",
                    fg_color="transparent",
                    border_color=GlassTheme.ACCENT_RED,
                    text_color=GlassTheme.TEXT_DANGER
                )
                self.btn_test.configure(state="normal")
            else:  # IDLE
                self.status_badge.configure(
                    text="● IDLE",
                    fg_color=GlassTheme.CARD_BG_SECONDARY,
                    text_color=GlassTheme.TEXT_MUTED
                )
                self.btn_resume.configure(
                    text="Next",
                    state="normal",
                    fg_color=GlassTheme.ACCENT_PRIMARY,
                    text_color="#FFFFFF"
                )
                self.btn_stop.configure(
                    text="Stop",
                    state="disabled",
                    fg_color="transparent",
                    border_color=GlassTheme.ACCENT_RED,
                    text_color=GlassTheme.TEXT_DANGER
                )
                self.btn_test.configure(state="normal")
                self.btn_test.configure(state="normal")
                self.btn_resume.configure(
                    text="Mark Done",
                    state="disabled",
                    fg_color="#143A22",
                    text_color=GlassTheme.TEXT_MUTED
                )

        self.after(0, _update)

    def _on_range_entry_changed(self, event=None):
        try:
            s_str = self.entry_start_row.get().strip()
            if hasattr(self, 'btn_next_step') and hasattr(self, 'orchestrator'):
                if not (self.orchestrator.is_waiting_manual_step() or (hasattr(self.orchestrator, 'player') and self.orchestrator.player.is_playing())):
                    if s_str:
                        self.btn_next_step.configure(text="Next")
        except Exception:
            pass
        if self.on_range_changed:
            try:
                s_str = self.entry_start_row.get().strip()
                e_str = self.entry_end_row.get().strip()
                if s_str and e_str:
                    s = int(s_str)
                    e = int(e_str)
                    self.on_range_changed(s, e)
            except Exception:
                pass

    def _step_next_row(self):
        """Advances to next row (or resumes in WAITING_MANUAL)."""
        if hasattr(self.orchestrator, 'is_waiting_manual_step') and self.orchestrator.is_waiting_manual_step():
            self.resume_done_op()
            return

        try:
            cur = int(self.entry_start_row.get().strip() or "1")
            total = self.orchestrator.excel.get_row_count() if self.orchestrator and self.orchestrator.excel else 9999
            next_row = min(total, cur + 1)
            self.entry_start_row.delete(0, "end")
            self.entry_start_row.insert(0, str(next_row))
            self._on_range_entry_changed()
            if self.log_panel:
                self.log_panel.log(f"Moved to Row {next_row}", "INFO")
        except Exception:
            pass

    def _step_prev_row(self):
        try:
            cur = int(self.entry_start_row.get().strip() or "1")
            prev_row = max(1, cur - 1)
            self.entry_start_row.delete(0, "end")
            self.entry_start_row.insert(0, str(prev_row))
            self._on_range_entry_changed()
            if self.log_panel:
                self.log_panel.log(f"Moved back to Row {prev_row}", "INFO")
        except Exception:
            pass

    def on_csv_loaded(self, filepath: str = None):
        """Called when a new CSV dataset is loaded into the engine."""
        row_count = self.orchestrator.excel.get_row_count() if self.orchestrator and self.orchestrator.excel else 0
        if row_count > 0:
            start_row = 1
            if filepath:
                import os
                from shohoj_macro.core.settings_manager import SettingsManager
                csv_name = os.path.basename(filepath)
                sm = SettingsManager()
                saved_row = sm.config.get("csv_states", {}).get(csv_name)
                if saved_row and isinstance(saved_row, int) and 1 <= saved_row <= row_count:
                    start_row = saved_row

            self.entry_start_row.delete(0, "end")
            self.entry_start_row.insert(0, str(start_row))

            self.entry_end_row.delete(0, "end")
            self.entry_end_row.insert(0, str(row_count))

            self._on_range_entry_changed()

    def _get_op_params(self):
        try:
            start = int(self.entry_start_row.get() or "1")
        except Exception:
            start = 1
        try:
            end = int(self.entry_end_row.get() or "9999")
        except Exception:
            end = 9999
        url = self.entry_url.get().strip()
        return start, end, url

    def _get_speed_multiplier(self) -> float:
        val = getattr(self, 'opt_speed', None)
        if not val:
            return 1.0
        txt = val.get()
        if "80s" in txt or "Stealth" in txt:
            return 0.025  # 2.0s baseline / 0.025 = 80s total (~4.7s per field)
        elif "1s" in txt or "Instant" in txt:
            return 4.0   # 2.0s baseline / 4.0 = 0.5s total (< 1s)
        elif "2s" in txt or "Turbo" in txt:
            return 1.0   # 2.0s baseline = 2.0s total
        elif "4s" in txt or "Optimal" in txt:
            return 0.5   # 2.0s baseline / 0.5 = 4.0s total
        elif "8s" in txt or "Normal" in txt:
            return 0.25  # 2.0s baseline / 0.25 = 8.0s total
        return 1.0

    def _on_concurrency_changed(self, val: str):
        c = self._get_concurrency()
        self.settings_mgr.set("orchestrator", "concurrency", c)
        if self.log_panel:
            self.log_panel.log(f"Multi-Profile Concurrency set to {c} profile(s).", "INFO")
        try:
            start_val = int(self.entry_start_row.get().strip() or "1")
            end_val = int(self.entry_end_row.get().strip() or "9999")
            if c > 1 and end_val <= start_val:
                self.entry_end_row.delete(0, "end")
                self.entry_end_row.insert(0, str(start_val + c - 1))
        except Exception:
            pass
        self._on_range_entry_changed()

    def _get_concurrency(self) -> int:
        val = getattr(self, 'opt_concurrency', None)
        if not val:
            return 1
        txt = val.get()
        import re
        m = re.search(r'(\d+)', txt)
        return int(m.group(1)) if m else 1

    def test_run_op(self):
        if not self.selected_macro_path:
            messagebox.showwarning("No Macro", "Please select a .shj macro template first.")
            return
        start, end, url = self._get_op_params()
        if not url and self.log_panel:
            self.log_panel.log("No Target URL provided. Operating on active window.", "INFO")

        conf_word = self.entry_confirmation_word.get().strip() or "Complete"
        action = self.opt_completion_action.get()
        semi_auto = bool(self.switch_semi_automated.get())
        fast_fill = bool(self.switch_fast_fill.get())
        speed = self._get_speed_multiplier()

        if self.log_panel:
            self.log_panel.log(f"Starting SUPERVISED TRIAL RUN (Fast-Fill: {fast_fill}, Speed: {speed:.1f}x)...", "WARNING")

        self.set_execution_state("RUNNING", start, start)

        self.orchestrator.execute_operation(
            start_row=start,
            end_row=start,
            macro_path=self.selected_macro_path,
            target_url=url,
            test_run=True,
            supervised=True,
            auto_launch_profiles=bool(self.switch_auto_profile.get()),
            semi_automated=semi_auto,
            confirmation_word=conf_word,
            completion_action=action,
            fast_fill=fast_fill,
            speed=speed,
            concurrency=1,
        )

    def next_step_op(self):
        """Runs the next stage of the current row, or starts Step 1 of the row in Start Row."""
        # Paused between stages -> run the next stage of the same row
        if hasattr(self.orchestrator, 'is_waiting_stage') and self.orchestrator.is_waiting_stage():
            nxt = (getattr(self.orchestrator, 'current_stage', 0) or 0) + 1
            if self.log_panel:
                self.log_panel.log(f"⏩ Running Step {nxt}...", "INFO")
            self.orchestrator.advance_stage()
            return

        # All stages done -> waiting for Mark Done; clicking Next Step automatically marks done and advances to next row!
        if hasattr(self.orchestrator, 'is_waiting_manual_step') and self.orchestrator.is_waiting_manual_step():
            self.resume_done_op()
            return

        if not self.selected_macro_path:
            messagebox.showwarning("No Macro", "Please select a .shj macro template first.")
            return

        start, end, url = self._get_op_params()
        if not url and self.log_panel:
            self.log_panel.log("No Target URL provided. Operating on active window.", "INFO")

        conf_word = self.entry_confirmation_word.get().strip() or "Complete"
        action = self.opt_completion_action.get()
        fast_fill = bool(self.switch_fast_fill.get())
        speed = self._get_speed_multiplier()
        concurrency = self._get_concurrency()

        if self.log_panel:
            self.log_panel.log(f"Executing Step Config for Row {start} (Batch: {concurrency}, Fast-Fill: {fast_fill}, Speed: {speed:.1f}x)...", "INFO")

        self.set_execution_state("RUNNING", start, end)

        self.orchestrator.execute_operation(
            start_row=start,
            end_row=end,
            macro_path=self.selected_macro_path,
            target_url=url,
            test_run=False,
            supervised=False,
            auto_launch_profiles=bool(self.switch_auto_profile.get()),
            semi_automated=True,
            confirmation_word=conf_word,
            completion_action=action,
            fast_fill=fast_fill,
            speed=speed,
            concurrency=concurrency,
        )

    def start_op(self):
        if not self.selected_macro_path:
            messagebox.showwarning("No Macro", "Please select a .shj macro template first.")
            return
        start, end, url = self._get_op_params()
        if not url and self.log_panel:
            self.log_panel.log("No Target URL provided. Operating on active window.", "INFO")

        conf_word = self.entry_confirmation_word.get().strip() or "Complete"
        action = self.opt_completion_action.get()
        semi_auto = bool(self.switch_semi_automated.get())
        fast_fill = bool(self.switch_fast_fill.get())
        speed = self._get_speed_multiplier()
        concurrency = self._get_concurrency()

        if self.log_panel:
            self.log_panel.log(f"Starting Bulk Execution (Batch: {concurrency}, Fast-Fill: {fast_fill}, Speed: {speed:.1f}x, Semi-Auto: {semi_auto}, Word: '{conf_word}')...", "SUCCESS")

        self.set_execution_state("RUNNING", start, end)

        self.orchestrator.execute_operation(
            start_row=start,
            end_row=end,
            macro_path=self.selected_macro_path,
            target_url=url,
            test_run=False,
            supervised=False,
            auto_launch_profiles=bool(self.switch_auto_profile.get()),
            semi_automated=semi_auto,
            confirmation_word=conf_word,
            completion_action=action,
            fast_fill=fast_fill,
            speed=speed,
            concurrency=concurrency,
        )

    def resume_done_op(self):
        conf_word = self.entry_confirmation_word.get().strip() or "Complete"
        action = self.opt_completion_action.get()

        # F9 between stages acts as 'Next Step' (never skips the remaining stages)
        if hasattr(self.orchestrator, 'is_waiting_stage') and self.orchestrator.is_waiting_stage():
            self.next_step_op()
            return

        if hasattr(self.orchestrator, 'is_waiting_manual_step') and self.orchestrator.is_waiting_manual_step():
            self.orchestrator.resume_manual_step(conf_word=conf_word, action=action)
            if self.log_panel:
                self.log_panel.log(f"Marked Row Complete ('{conf_word}'). Advancing and filling next row...", "SUCCESS")
        elif hasattr(self.orchestrator.player, 'resume') and self.orchestrator.player.is_paused():
            self.orchestrator.player.resume()
        else:
            self.next_step_op()

    def stop_op(self):
        self.orchestrator.stop()
        self.set_execution_state("STOPPED")
        if self.log_panel:
            self.log_panel.log("Stopping Operation...", "WARNING")

    def _on_log(self, msg: str):
        if self.log_panel:
            self.after(0, lambda: self.log_panel.log(msg, "INFO"))

    def _show_intercept_popup(self, event, resume_callback):
        def popup_logic():
            self.orchestrator.cdp.highlight_element(event.selector)
            ans = messagebox.askyesno(
                "Supervised Action",
                f"Ready to execute action on:\n{event.selector}\n\nIs the red-highlighted element correct?"
            )
            self.orchestrator.cdp.clear_highlights()
            resume_callback(ans)

        self.after(0, popup_logic)
