"""
Interactive Visual Timeline & Step-by-Step Action Card Editor (v3.0.0 Enterprise)
Provides card-based step visualization, multi-selection, bulk operations, visual anchor snipping, search filter and tooltips.
"""

import tkinter as tk
from tkinter import messagebox, simpledialog
import customtkinter as ctk
from typing import Callable, Optional
from shohoj_macro.core.events import MacroEvent, EventType
from shohoj_macro.gui.glass_theme import GlassTheme, GlassCard, GlassButton, GlassTooltip
from shohoj_macro.gui.icon_manager import IconManager
from shohoj_macro.gui.action_dialogs import MouseActionDialog, DelayActionDialog, TextTypeActionDialog


class TimelineTableEditor(GlassCard):
    """Visual 4-column card-grid timeline editor with multi-selection, visual anchors, and bulk operations."""

    GRID_COLUMNS = 4

    def __init__(
        self,
        master,
        csv_engine=None,
        on_events_modified: Callable[[], None] = None,
        on_step_selected: Callable[[int], None] = None,
        on_trigger_snipper: Callable[[], None] = None,
        **kwargs,
    ):
        super().__init__(master, **kwargs)
        self.csv_engine = csv_engine
        self.on_events_modified = on_events_modified
        self.on_step_selected = on_step_selected
        self.on_trigger_snipper = on_trigger_snipper
        self.events: list[MacroEvent] = []
        self._filter_query = ""

        # Card view state
        self._selected_indices: set[int] = set()
        self._last_clicked_idx: Optional[int] = None
        self._active_step_idx: Optional[int] = None
        self._card_widgets: dict[int, dict] = {}
        self._visible_indices: list[int] = []
        self._empty_label: Optional[ctk.CTkLabel] = None

        self._build_toolbar()
        self._build_card_list()
        self._build_context_menu()

    def _build_toolbar(self):
        # 1. Top Title & Search Bar
        self.top_bar = ctk.CTkFrame(self, fg_color="transparent")
        self.top_bar.pack(fill="x", padx=12, pady=(10, 6))

        title_frame = ctk.CTkFrame(self.top_bar, fg_color="transparent")
        title_frame.pack(side="left")

        ctk.CTkLabel(
            title_frame,
            text="⚡ Action Sequence Timeline",
            font=ctk.CTkFont(family=GlassTheme.FONT_FAMILY, size=13, weight="bold"),
            text_color=GlassTheme.TEXT_PRIMARY,
        ).pack(side="left")

        # Search / Filter Bar
        self.search_entry = ctk.CTkEntry(
            self.top_bar,
            placeholder_text="Filter actions...",
            width=200,
            height=28,
            corner_radius=8,
            fg_color=GlassTheme.CARD_BG_SECONDARY,
            border_color=GlassTheme.CARD_BORDER,
            border_width=1,
            text_color=GlassTheme.TEXT_PRIMARY,
            font=ctk.CTkFont(family=GlassTheme.FONT_FAMILY, size=11),
        )
        self.search_entry.pack(side="right")
        self.search_entry.bind("<KeyRelease>", lambda e: self._on_filter_changed())

        # 2. Action Buttons Toolbar (Linear / Fluent 2 Dark Matched)
        self.toolbar = ctk.CTkFrame(self, fg_color="transparent")
        self.toolbar.pack(fill="x", padx=12, pady=(0, 8))

        # Snip Visual Anchor Button
        self.btn_snip = ctk.CTkButton(
            self.toolbar,
            text=" Snip Anchor",
            image=IconManager.get_icon("snip", color=GlassTheme.ACCENT_PURPLE, size=(13, 13)),
            compound="left",
            width=104,
            height=28,
            corner_radius=8,
            fg_color=GlassTheme.CARD_BG_SECONDARY,
            hover_color=GlassTheme.CARD_BG_HOVER,
            text_color=GlassTheme.TEXT_PRIMARY,
            border_width=1,
            border_color=GlassTheme.CARD_BORDER,
            font=ctk.CTkFont(family=GlassTheme.FONT_FAMILY, size=11, weight="bold"),
            command=self._on_snip_click,
        )
        self.btn_snip.pack(side="left", padx=(0, 4))
        GlassTooltip(self.btn_snip, "Freeze screen and crop a visual button anchor (Zero-AI CV Auto-Adjust)")

        # Add Action Button
        self.btn_add = ctk.CTkButton(
            self.toolbar,
            text=" Add Action",
            image=IconManager.get_icon("add", color=GlassTheme.ACCENT_PRIMARY, size=(13, 13)),
            compound="left",
            width=98,
            height=28,
            corner_radius=8,
            fg_color=GlassTheme.CARD_BG_SECONDARY,
            hover_color=GlassTheme.CARD_BG_HOVER,
            text_color=GlassTheme.TEXT_PRIMARY,
            border_width=1,
            border_color=GlassTheme.CARD_BORDER,
            font=ctk.CTkFont(family=GlassTheme.FONT_FAMILY, size=11, weight="bold"),
            command=self._add_action_popup,
        )
        self.btn_add.pack(side="left", padx=2)
        GlassTooltip(self.btn_add, "Add a new mouse, keyboard or delay step")

        self.btn_edit = ctk.CTkButton(
            self.toolbar,
            text=" Edit",
            image=IconManager.get_icon("edit", color=GlassTheme.TEXT_SECONDARY, size=(13, 13)),
            compound="left",
            width=68,
            height=28,
            corner_radius=8,
            fg_color=GlassTheme.CARD_BG_SECONDARY,
            hover_color=GlassTheme.CARD_BG_HOVER,
            text_color=GlassTheme.TEXT_PRIMARY,
            border_width=1,
            border_color=GlassTheme.CARD_BORDER,
            font=ctk.CTkFont(family=GlassTheme.FONT_FAMILY, size=11),
            command=self._edit_selected,
        )
        self.btn_edit.pack(side="left", padx=2)
        GlassTooltip(self.btn_edit, "Edit parameters of selected action (Double-click)")

        self.btn_dup = ctk.CTkButton(
            self.toolbar,
            text=" Duplicate",
            image=IconManager.get_icon("duplicate", color=GlassTheme.TEXT_SECONDARY, size=(13, 13)),
            compound="left",
            width=90,
            height=28,
            corner_radius=8,
            fg_color=GlassTheme.CARD_BG_SECONDARY,
            hover_color=GlassTheme.CARD_BG_HOVER,
            text_color=GlassTheme.TEXT_SECONDARY,
            border_width=1,
            border_color=GlassTheme.CARD_BORDER,
            font=ctk.CTkFont(family=GlassTheme.FONT_FAMILY, size=11),
            command=self._duplicate_selected,
        )
        self.btn_dup.pack(side="left", padx=2)
        GlassTooltip(self.btn_dup, "Duplicate selected action(s) (Ctrl+D)")

        self.btn_toggle = ctk.CTkButton(
            self.toolbar,
            text=" Toggle",
            image=IconManager.get_icon("toggle", color=GlassTheme.TEXT_SECONDARY, size=(13, 13)),
            compound="left",
            width=76,
            height=28,
            corner_radius=8,
            fg_color=GlassTheme.CARD_BG_SECONDARY,
            hover_color=GlassTheme.CARD_BG_HOVER,
            text_color=GlassTheme.TEXT_SECONDARY,
            border_width=1,
            border_color=GlassTheme.CARD_BORDER,
            font=ctk.CTkFont(family=GlassTheme.FONT_FAMILY, size=11),
            command=self._toggle_selected,
        )
        self.btn_toggle.pack(side="left", padx=2)
        GlassTooltip(self.btn_toggle, "Enable or disable selected action(s)")

        self.btn_del = ctk.CTkButton(
            self.toolbar,
            text=" Delete",
            image=IconManager.get_icon("delete", color=GlassTheme.TEXT_DANGER, size=(13, 13)),
            compound="left",
            width=76,
            height=28,
            corner_radius=8,
            fg_color=GlassTheme.CARD_BG_SECONDARY,
            hover_color=GlassTheme.BG_DANGER_SUBTLE,
            text_color=GlassTheme.TEXT_DANGER,
            border_width=1,
            border_color=GlassTheme.CARD_BORDER,
            font=ctk.CTkFont(family=GlassTheme.FONT_FAMILY, size=11, weight="bold"),
            command=self._delete_selected,
        )
        self.btn_del.pack(side="left", padx=2)
        GlassTooltip(self.btn_del, "Delete selected action(s) (Delete key)")

        # Right side: Move Up / Down / Clear All
        self.btn_clear = ctk.CTkButton(
            self.toolbar,
            text=" Clear All",
            image=IconManager.get_icon("clear", color=GlassTheme.TEXT_MUTED, size=(12, 12)),
            compound="left",
            width=84,
            height=28,
            corner_radius=8,
            fg_color=GlassTheme.CARD_BG_SECONDARY,
            hover_color=GlassTheme.CARD_BG_HOVER,
            text_color=GlassTheme.TEXT_MUTED,
            border_width=1,
            border_color=GlassTheme.CARD_BORDER,
            font=ctk.CTkFont(family=GlassTheme.FONT_FAMILY, size=10),
            command=self._clear_all,
        )
        self.btn_clear.pack(side="right", padx=(4, 0))
        GlassTooltip(self.btn_clear, "Remove all actions from the timeline")

        self.btn_down = ctk.CTkButton(
            self.toolbar,
            text=" Down",
            image=IconManager.get_icon("down", color=GlassTheme.TEXT_SECONDARY, size=(12, 12)),
            compound="left",
            width=68,
            height=28,
            corner_radius=8,
            fg_color=GlassTheme.CARD_BG_SECONDARY,
            hover_color=GlassTheme.CARD_BG_HOVER,
            text_color=GlassTheme.TEXT_SECONDARY,
            border_width=1,
            border_color=GlassTheme.CARD_BORDER,
            font=ctk.CTkFont(family=GlassTheme.FONT_FAMILY, size=10, weight="bold"),
            command=self._move_down,
        )
        self.btn_down.pack(side="right", padx=2)
        GlassTooltip(self.btn_down, "Move selected action down")

        self.btn_up = ctk.CTkButton(
            self.toolbar,
            text=" Up",
            image=IconManager.get_icon("up", color=GlassTheme.TEXT_SECONDARY, size=(12, 12)),
            compound="left",
            width=60,
            height=28,
            corner_radius=8,
            fg_color=GlassTheme.CARD_BG_SECONDARY,
            hover_color=GlassTheme.CARD_BG_HOVER,
            text_color=GlassTheme.TEXT_SECONDARY,
            border_width=1,
            border_color=GlassTheme.CARD_BORDER,
            font=ctk.CTkFont(family=GlassTheme.FONT_FAMILY, size=10, weight="bold"),
            command=self._move_up,
        )
        self.btn_up.pack(side="right", padx=2)
        GlassTooltip(self.btn_up, "Move selected action up")

    def _build_card_list(self):
        # Framed container with subtle border and dark surface (no white gap)
        self.list_container = ctk.CTkFrame(
            self,
            fg_color=GlassTheme.SURFACE_BASE,
            border_color=GlassTheme.CARD_BORDER,
            border_width=1,
            corner_radius=10,
        )
        self.list_container.pack(fill="both", expand=True, padx=12, pady=(0, 12))

        self.cards_scroll = ctk.CTkScrollableFrame(
            self.list_container,
            fg_color="transparent",
            corner_radius=8,
            scrollbar_button_color=GlassTheme.CARD_BG_ELEVATED,
            scrollbar_button_hover_color=GlassTheme.CARD_BG_HOVER,
        )
        self.cards_scroll.pack(fill="both", expand=True, padx=4, pady=4)

        # Configure 4 equal-width columns for horizontal card grid
        for col in range(self.GRID_COLUMNS):
            self.cards_scroll.grid_columnconfigure(col, weight=1, uniform="card_col")

        # Keyboard shortcuts on container & scrollable canvas
        for widget in (self, self.list_container, self.cards_scroll, self.cards_scroll._parent_canvas):
            widget.bind("<Delete>", lambda e: self._delete_selected())
            widget.bind("<Control-a>", lambda e: self._select_all())
            widget.bind("<Control-d>", lambda e: self._duplicate_selected())
            widget.bind("<Left>", lambda e: self._navigate_selection(-1))
            widget.bind("<Right>", lambda e: self._navigate_selection(1))
            widget.bind("<Up>", lambda e: self._navigate_selection(-self.GRID_COLUMNS))
            widget.bind("<Down>", lambda e: self._navigate_selection(self.GRID_COLUMNS))

        # Update summary wraplength when container resizes
        self.cards_scroll.bind("<Configure>", self._on_scroll_resize)
        self._show_empty_state("No actions in timeline yet.\nClick '+ Add Action' or Record to begin.")

    def _on_scroll_resize(self, event=None):
        width = self.cards_scroll.winfo_width()
        if width <= 40:
            return
        col_w = width // self.GRID_COLUMNS
        wrap_w = max(110, col_w - 36)
        for info in self._card_widgets.values():
            lbl = info.get("summary_lbl")
            if lbl and lbl.winfo_exists():
                lbl.configure(wraplength=wrap_w)

    def _show_empty_state(self, text: str):
        if self._empty_label and self._empty_label.winfo_exists():
            self._empty_label.configure(text=text)
            return
        self._empty_label = ctk.CTkLabel(
            self.cards_scroll,
            text=text,
            font=ctk.CTkFont(family=GlassTheme.FONT_FAMILY, size=12),
            text_color=GlassTheme.TEXT_MUTED,
            justify="center",
        )
        self._empty_label.grid(row=0, column=0, columnspan=self.GRID_COLUMNS, sticky="nsew", pady=48)

    def _hide_empty_state(self):
        if self._empty_label and self._empty_label.winfo_exists():
            self._empty_label.destroy()
        self._empty_label = None

    def _get_event_accent(self, ev: MacroEvent) -> tuple[str, str]:
        """Returns (accent_fg, badge_bg) for the event category."""
        t = ev.event_type
        if t in (EventType.CDP_PHYSICAL_INPUT, EventType.NST_PREPARE_PROFILE):
            return GlassTheme.ACCENT_CYAN, GlassTheme.BG_INFO_SUBTLE
        if t == EventType.DELAY:
            return GlassTheme.ACCENT_ORANGE, GlassTheme.BG_WARN_SUBTLE
        if t in (EventType.VISUAL_ANCHOR_CLICK, EventType.WAIT_UNTIL_FRAME_APPEARS, EventType.WAIT_UNTIL_FRAME_DISAPPEARS, EventType.AI_CAPTCHA_SOLVE):
            return GlassTheme.ACCENT_PURPLE, GlassTheme.BG_PURPLE_SUBTLE
        if t in (EventType.HUMAN_WANDER_ZONE, EventType.HUMAN_WANDER_SLOW, EventType.HUMAN_SCROLL_PEEK):
            return GlassTheme.ACCENT_EMERALD, GlassTheme.BG_SUCCESS_SUBTLE
        return GlassTheme.ACCENT_BLUE, GlassTheme.BG_INFO_SUBTLE

    def _create_card(self, idx: int, ev: MacroEvent, grid_pos: int):
        """Creates and places a single action card in a 4-column horizontal grid."""
        accent_fg, badge_bg = self._get_event_accent(ev)
        is_disabled = not ev.enabled
        is_selected = idx in self._selected_indices
        is_active = idx == self._active_step_idx

        fg, border, border_w = self._compute_card_colors(is_selected, is_active, is_disabled)

        row = grid_pos // self.GRID_COLUMNS
        col = grid_pos % self.GRID_COLUMNS

        card = ctk.CTkFrame(
            self.cards_scroll,
            fg_color=fg,
            border_color=border,
            border_width=border_w,
            corner_radius=10,
        )
        card.grid(row=row, column=col, padx=4, pady=4, sticky="nsew")

        # Top accent strip
        accent_bar = ctk.CTkFrame(
            card,
            height=3,
            corner_radius=2,
            fg_color=GlassTheme.TEXT_MUTED if is_disabled else accent_fg,
        )
        accent_bar.pack(fill="x", padx=8, pady=(6, 0))

        # Main content column
        body = ctk.CTkFrame(card, fg_color="transparent")
        body.pack(fill="both", expand=True, padx=9, pady=(6, 8))

        # Row 1: Step # + Active Toggle Pill
        header = ctk.CTkFrame(body, fg_color="transparent")
        header.pack(fill="x")

        step_badge = ctk.CTkLabel(
            header,
            text=f"#{idx + 1}",
            width=28,
            height=20,
            corner_radius=6,
            fg_color=GlassTheme.CARD_BG_ELEVATED,
            text_color=GlassTheme.TEXT_MUTED if is_disabled else GlassTheme.TEXT_SECONDARY,
            font=ctk.CTkFont(family=GlassTheme.FONT_FAMILY_CODE, size=10, weight="bold"),
        )
        step_badge.pack(side="left")

        status_btn = ctk.CTkButton(
            header,
            text="● ON" if ev.enabled else "○ OFF",
            width=52,
            height=20,
            corner_radius=6,
            fg_color=GlassTheme.BG_SUCCESS_SUBTLE if ev.enabled else GlassTheme.CARD_BG_SECONDARY,
            hover_color=GlassTheme.CARD_BG_HOVER,
            text_color=GlassTheme.TEXT_SUCCESS if ev.enabled else GlassTheme.TEXT_MUTED,
            border_width=1,
            border_color=GlassTheme.CARD_BORDER,
            font=ctk.CTkFont(family=GlassTheme.FONT_FAMILY, size=9, weight="bold"),
            command=lambda i=idx: self._toggle_single(i),
        )
        status_btn.pack(side="right")

        # Row 2: Category Icon + Type Badge
        icon = ev.get_category_icon()
        type_title = ev.event_type.value.replace("_", " ").title()
        type_badge = ctk.CTkLabel(
            body,
            text=f" {icon} {type_title} ",
            height=20,
            corner_radius=6,
            anchor="w",
            fg_color=GlassTheme.CARD_BG_SECONDARY if is_disabled else badge_bg,
            text_color=GlassTheme.TEXT_MUTED if is_disabled else accent_fg,
            font=ctk.CTkFont(family=GlassTheme.FONT_FAMILY, size=10, weight="bold"),
        )
        type_badge.pack(anchor="w", pady=(6, 0))

        # Row 3: Action Parameters & Details
        scroll_w = self.cards_scroll.winfo_width()
        wrap_w = max(110, (scroll_w // self.GRID_COLUMNS) - 36) if scroll_w > 40 else 150
        summary_lbl = ctk.CTkLabel(
            body,
            text=ev.get_summary(),
            anchor="nw",
            justify="left",
            wraplength=wrap_w,
            text_color=GlassTheme.TEXT_MUTED if is_disabled else GlassTheme.TEXT_PRIMARY,
            font=ctk.CTkFont(family=GlassTheme.FONT_FAMILY, size=11),
        )
        summary_lbl.pack(fill="both", expand=True, pady=(5, 6))

        # Row 4: Footer with Delay Pill
        footer = ctk.CTkFrame(body, fg_color="transparent")
        footer.pack(fill="x", side="bottom")

        delay_badge = ctk.CTkLabel(
            footer,
            text=f" ⏱ {int(ev.delay_after_ms)}ms ",
            height=19,
            corner_radius=6,
            fg_color=GlassTheme.CARD_BG_SECONDARY,
            text_color=GlassTheme.TEXT_MUTED if is_disabled else GlassTheme.TEXT_SECONDARY,
            font=ctk.CTkFont(family=GlassTheme.FONT_FAMILY_CODE, size=9),
        )
        delay_badge.pack(side="left")

        # Bind mouse events to card and all non-button child widgets
        interactive_widgets = (card, accent_bar, body, header, footer, step_badge, type_badge, delay_badge, summary_lbl)
        for w in interactive_widgets:
            w.bind("<Button-1>", lambda e, i=idx: self._on_card_click(e, i))
            w.bind("<Double-Button-1>", lambda e, i=idx: self._on_card_double_click(i))
            w.bind("<Button-3>", lambda e, i=idx: self._on_card_right_click(e, i))

        self._card_widgets[idx] = {
            "card": card,
            "accent_bar": accent_bar,
            "accent_fg": accent_fg,
            "summary_lbl": summary_lbl,
            "status_btn": status_btn,
            "is_disabled": is_disabled,
        }

    def _compute_card_colors(self, is_selected: bool, is_active: bool, is_disabled: bool) -> tuple[str, str, int]:
        if is_active:
            return GlassTheme.BG_INFO_SUBTLE, GlassTheme.ACCENT_CYAN, 2
        if is_selected:
            return GlassTheme.BG_INFO_SUBTLE, GlassTheme.ACCENT_PRIMARY, 2
        if is_disabled:
            return GlassTheme.SURFACE_BASE, GlassTheme.CARD_BORDER, 1
        return GlassTheme.CARD_BG, GlassTheme.CARD_BORDER, 1

    def _update_selection_visuals(self):
        for idx, info in self._card_widgets.items():
            card = info["card"]
            if not card.winfo_exists():
                continue
            fg, border, border_w = self._compute_card_colors(
                idx in self._selected_indices,
                idx == self._active_step_idx,
                info["is_disabled"],
            )
            card.configure(fg_color=fg, border_color=border, border_width=border_w)

    def _on_card_click(self, event, idx: int):
        self.cards_scroll.focus_set()
        ctrl = bool(event.state & 0x0004)
        shift = bool(event.state & 0x0001)

        if shift and self._last_clicked_idx is not None and self._last_clicked_idx in self._visible_indices and idx in self._visible_indices:
            pos_a = self._visible_indices.index(self._last_clicked_idx)
            pos_b = self._visible_indices.index(idx)
            lo, hi = min(pos_a, pos_b), max(pos_a, pos_b)
            if not ctrl:
                self._selected_indices.clear()
            for v_idx in self._visible_indices[lo : hi + 1]:
                self._selected_indices.add(v_idx)
        elif ctrl:
            if idx in self._selected_indices:
                self._selected_indices.remove(idx)
            else:
                self._selected_indices.add(idx)
            self._last_clicked_idx = idx
        else:
            self._selected_indices = {idx}
            self._last_clicked_idx = idx

        self._update_selection_visuals()
        if self.on_step_selected and idx in self._selected_indices:
            self.on_step_selected(idx)

    def _on_card_double_click(self, idx: int):
        self._selected_indices = {idx}
        self._last_clicked_idx = idx
        self._update_selection_visuals()
        self._edit_selected()

    def _on_card_right_click(self, event, idx: int):
        if idx not in self._selected_indices:
            self._selected_indices = {idx}
            self._last_clicked_idx = idx
            self._update_selection_visuals()
        self.context_menu.post(event.x_root, event.y_root)

    def _navigate_selection(self, delta: int):
        if not self._visible_indices:
            return
        if not self._selected_indices:
            target = self._visible_indices[0]
        else:
            cur = max(self._selected_indices) if delta > 0 else min(self._selected_indices)
            if cur not in self._visible_indices:
                target = self._visible_indices[0]
            else:
                pos = self._visible_indices.index(cur)
                new_pos = max(0, min(len(self._visible_indices) - 1, pos + delta))
                target = self._visible_indices[new_pos]
        self._selected_indices = {target}
        self._last_clicked_idx = target
        self._update_selection_visuals()
        self._scroll_card_into_view(target)
        if self.on_step_selected:
            self.on_step_selected(target)

    def _scroll_card_into_view(self, idx: int):
        info = self._card_widgets.get(idx)
        if not info:
            return
        card = info["card"]
        if not card.winfo_exists():
            return
        try:
            canvas = self.cards_scroll._parent_canvas
            canvas.update_idletasks()
            bbox = canvas.bbox("all")
            if not bbox:
                return
            total_h = bbox[3] - bbox[1]
            if total_h <= 0:
                return
            card_y = card.winfo_y()
            card_h = card.winfo_height()
            view_h = canvas.winfo_height()
            top_frac, bot_frac = canvas.yview()
            view_top = top_frac * total_h
            view_bot = bot_frac * total_h
            if card_y < view_top:
                canvas.yview_moveto(max(0.0, card_y / total_h))
            elif card_y + card_h > view_bot:
                canvas.yview_moveto(min(1.0, (card_y + card_h - view_h) / total_h))
        except Exception:
            pass

    def _toggle_single(self, idx: int):
        if 0 <= idx < len(self.events):
            self.events[idx].enabled = not self.events[idx].enabled
            self.refresh()
            if self.on_events_modified:
                self.on_events_modified()

    def _build_context_menu(self):
        self.context_menu = tk.Menu(
            self,
            tearoff=0,
            bg=GlassTheme.CARD_BG_SECONDARY,
            fg=GlassTheme.TEXT_PRIMARY,
            activebackground=GlassTheme.ACCENT_PRIMARY,
            activeforeground="#FFFFFF",
            bd=1,
            relief="solid",
        )
        self.context_menu.add_command(label="📸 Snip Visual Anchor...", command=self._on_snip_click)
        self.context_menu.add_separator()
        self.context_menu.add_command(label="✏️ Edit Action...", command=self._edit_selected)
        self.context_menu.add_command(label="📋 Duplicate (Ctrl+D)", command=self._duplicate_selected)
        self.context_menu.add_command(label="👁️ Toggle Enable / Disable", command=self._toggle_selected)
        self.context_menu.add_command(label="⏱️ Adjust Delay...", command=self._batch_adjust_delay)
        self.context_menu.add_separator()
        self.context_menu.add_command(label="▲ Move Up", command=self._move_up)
        self.context_menu.add_command(label="▼ Move Down", command=self._move_down)
        self.context_menu.add_separator()
        self.context_menu.add_command(label="🗑️ Delete Selected (Del)", command=self._delete_selected)
        self.context_menu.add_command(label="🧹 Clear All Actions", command=self._clear_all)

    def _on_snip_click(self):
        if self.on_trigger_snipper:
            self.on_trigger_snipper()

    def set_events(self, events: list[MacroEvent]):
        self.events = list(events)
        self._selected_indices.clear()
        self._active_step_idx = None
        self.refresh()

    def get_events(self) -> list[MacroEvent]:
        return list(self.events)

    def append_event_live(self, ev: MacroEvent):
        """Appends a new event card live during recording."""
        idx = len(self.events)
        self.events.append(ev)
        query = self._filter_query.lower()
        if not query or query in ev.get_summary().lower() or query in ev.event_type.value.lower():
            self._hide_empty_state()
            grid_pos = len(self._visible_indices)
            self._visible_indices.append(idx)
            self._create_card(idx, ev, grid_pos=grid_pos)
            self.after(10, lambda: self.cards_scroll._parent_canvas.yview_moveto(1.0))

    def refresh(self):
        """Re-populates action cards based on current events and filter query."""
        for info in self._card_widgets.values():
            card = info["card"]
            if card.winfo_exists():
                card.destroy()
        self._card_widgets.clear()
        self._visible_indices.clear()
        self._hide_empty_state()

        # Prune out-of-range selections
        self._selected_indices = {i for i in self._selected_indices if 0 <= i < len(self.events)}

        query = self._filter_query.lower()
        for idx, ev in enumerate(self.events):
            summary = ev.get_summary()
            type_name = ev.event_type.value
            if query and (query not in summary.lower() and query not in type_name.lower()):
                continue
            grid_pos = len(self._visible_indices)
            self._visible_indices.append(idx)
            self._create_card(idx, ev, grid_pos=grid_pos)

        if not self._visible_indices:
            msg = (
                "No actions match your filter."
                if self.events and query
                else "No actions in timeline yet.\nClick '+ Add Action' or Record to begin."
            )
            self._show_empty_state(msg)

    def _on_filter_changed(self):
        self._filter_query = self.search_entry.get().strip()
        self.refresh()

    def highlight_step(self, step_idx: int):
        """Highlights the active executing step card."""
        if 0 <= step_idx < len(self.events):
            self._active_step_idx = step_idx
            self._selected_indices = {step_idx}
            self._update_selection_visuals()
            self._scroll_card_into_view(step_idx)

    def _get_selected_indices(self) -> list[int]:
        return sorted(i for i in self._selected_indices if 0 <= i < len(self.events))

    def _select_all(self):
        self._selected_indices = set(self._visible_indices)
        self._update_selection_visuals()
        return "break"

    def _edit_selected(self):
        indices = self._get_selected_indices()
        if not indices:
            return
        idx = indices[0]
        ev = self.events[idx]
        t = ev.event_type

        def on_save(updated_ev: MacroEvent):
            self.events[idx] = updated_ev
            self.refresh()
            if self.on_events_modified:
                self.on_events_modified()

        if t in (EventType.MOUSE_CLICK, EventType.MOUSE_MOVE, EventType.MOUSE_DOWN, EventType.MOUSE_UP, EventType.HUMAN_WANDER_ZONE, EventType.VISUAL_ANCHOR_CLICK):
            MouseActionDialog(self, ev, on_save)
        elif t == EventType.DELAY:
            DelayActionDialog(self, ev, on_save)
        elif t == EventType.TEXT_TYPE:
            TextTypeActionDialog(self, ev, on_save, csv_engine=self.csv_engine)
        elif t in (EventType.CDP_PHYSICAL_INPUT, EventType.NST_PREPARE_PROFILE, EventType.AI_CAPTCHA_SOLVE):
            from shohoj_macro.gui.action_dialogs import CDPActionDialog
            CDPActionDialog(self, ev, on_save, csv_engine=self.csv_engine)

    def _duplicate_selected(self):
        indices = self._get_selected_indices()
        if not indices:
            return
        import copy
        new_indices = []
        offset = 0
        for idx in indices:
            actual_idx = idx + offset
            dup_ev = copy.deepcopy(self.events[actual_idx])
            dup_ev.id = f"{dup_ev.id}_c"
            self.events.insert(actual_idx + 1, dup_ev)
            new_indices.append(actual_idx + 1)
            offset += 1

        self._selected_indices = set(new_indices)
        self.refresh()
        if self.on_events_modified:
            self.on_events_modified()

    def _toggle_selected(self):
        indices = self._get_selected_indices()
        if not indices:
            return
        for idx in indices:
            if 0 <= idx < len(self.events):
                self.events[idx].enabled = not self.events[idx].enabled
        self.refresh()
        if self.on_events_modified:
            self.on_events_modified()

    def _delete_selected(self):
        indices = self._get_selected_indices()
        if not indices:
            return

        for idx in reversed(indices):
            if 0 <= idx < len(self.events):
                self.events.pop(idx)

        self._selected_indices.clear()
        self.refresh()
        if self.on_events_modified:
            self.on_events_modified()

    def _clear_all(self):
        if not self.events:
            return
        if messagebox.askyesno("Clear All", "Are you sure you want to remove all actions from the timeline?"):
            self.events.clear()
            self._selected_indices.clear()
            self._active_step_idx = None
            self.refresh()
            if self.on_events_modified:
                self.on_events_modified()

    def _batch_adjust_delay(self):
        indices = self._get_selected_indices()
        if not indices:
            return
        val = simpledialog.askinteger("Adjust Delay", "Set delay (ms) for all selected actions:", parent=self, minvalue=0, maxvalue=60000)
        if val is not None:
            for idx in indices:
                if 0 <= idx < len(self.events):
                    self.events[idx].delay_after_ms = float(val)
            self.refresh()
            if self.on_events_modified:
                self.on_events_modified()

    def _move_up(self):
        indices = self._get_selected_indices()
        if not indices or indices[0] == 0:
            return
        for idx in indices:
            self.events[idx - 1], self.events[idx] = self.events[idx], self.events[idx - 1]
        self._selected_indices = {i - 1 for i in indices}
        self.refresh()
        if self.on_events_modified:
            self.on_events_modified()

    def _move_down(self):
        indices = self._get_selected_indices()
        if not indices or indices[-1] >= len(self.events) - 1:
            return
        for idx in reversed(indices):
            self.events[idx + 1], self.events[idx] = self.events[idx], self.events[idx + 1]
        self._selected_indices = {i + 1 for i in indices}
        self.refresh()
        if self.on_events_modified:
            self.on_events_modified()

    def _add_action_popup(self):
        menu = tk.Menu(self, tearoff=0, bg="#161928", fg="#FFFFFF", activebackground="#00F0FF", activeforeground="#000000", bd=1)

        def _add(ev_type: EventType):
            ev = MacroEvent(event_type=ev_type, delay_after_ms=200)
            if ev_type == EventType.MOUSE_CLICK:
                ev.x, ev.y = 500, 500
            self.events.append(ev)
            self._selected_indices = {len(self.events) - 1}
            self.refresh()
            self._scroll_card_into_view(len(self.events) - 1)
            if self.on_events_modified:
                self.on_events_modified()

        menu.add_command(label="🖱️ Mouse Click", command=lambda: _add(EventType.MOUSE_CLICK))
        menu.add_command(label="⌨️ Text Typing", command=lambda: _add(EventType.TEXT_TYPE))
        menu.add_command(label="⏳ Delay", command=lambda: _add(EventType.DELAY))
        menu.add_separator()
        menu.add_command(label="🌐 CDP Physical Input", command=lambda: _add(EventType.CDP_PHYSICAL_INPUT))
        menu.add_command(label="🌐 NST Prepare Profile", command=lambda: _add(EventType.NST_PREPARE_PROFILE))
        menu.add_command(label="🤖 AI Captcha Solve", command=lambda: _add(EventType.AI_CAPTCHA_SOLVE))

        # Post below the button
        x = self.btn_add.winfo_rootx()
        y = self.btn_add.winfo_rooty() + self.btn_add.winfo_height()
        menu.post(x, y)
