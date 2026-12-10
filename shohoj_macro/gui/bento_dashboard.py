"""
Tessel-Inspired Studio Bento Dashboard for ShohojMacro.
Displays workload summary, active macro controls, supersampled circular gauges,
and quick-load Ballot Config / recent macros in a clean card grid.
"""

import os
import sys
from datetime import datetime
from PIL import Image, ImageDraw
import customtkinter as ctk

from shohoj_macro.gui.glass_theme import GlassTheme, GlassCard, ModernBadge
from shohoj_macro.gui.icon_manager import IconManager


def render_arc_gauge(
    percent: float,
    size: int = 104,
    stroke: int = 9,
    track_color: str = "#E5E7EB",
    fill_color: str = "#111318",
) -> ctk.CTkImage:
    """Render a 3x supersampled anti-aliased circular arc gauge via Pillow."""
    scale = 3
    s = size * scale
    pad = (stroke * scale) // 2 + 4
    img = Image.new("RGBA", (s, s), (0, 0, 0, 0))
    draw = ImageDraw.Draw(img)

    bbox = [pad, pad, s - pad, s - pad]
    draw.arc(bbox, start=0, end=360, fill=track_color, width=stroke * scale)

    clamped = max(0.0, min(100.0, float(percent)))
    if clamped > 0.5:
        sweep = (clamped / 100.0) * 360.0
        draw.arc(bbox, start=-90, end=-90 + sweep, fill=fill_color, width=stroke * scale)

    img = img.resize((size, size), Image.Resampling.LANCZOS)
    return ctk.CTkImage(light_image=img, dark_image=img, size=(size, size))


class StudioBentoDashboard(ctk.CTkScrollableFrame):
    """Bento-grid Studio overview modeled after minimal studio workload dashboards."""

    def __init__(
        self,
        master,
        on_open_builder=None,
        on_open_ops=None,
        on_toggle_record=None,
        on_toggle_play=None,
        on_open_macro=None,
        on_save_macro=None,
        on_load_macro_path=None,
        **kwargs,
    ):
        super().__init__(master, fg_color="transparent", **kwargs)
        self.on_open_builder = on_open_builder
        self.on_open_ops = on_open_ops
        self.on_toggle_record = on_toggle_record
        self.on_toggle_play = on_toggle_play
        self.on_open_macro = on_open_macro
        self.on_save_macro = on_save_macro
        self.on_load_macro_path = on_load_macro_path

        self._last_stats = {
            "macro_name": "Untitled Macro",
            "step_count": 0,
            "scope": "No dataset loaded",
            "total": 0,
            "done": 0,
            "pending": 0,
            "humanizer": True,
        }

        self._build_ui()
        self._populate_recent_macros()

    def _build_ui(self):
        self.grid_columnconfigure((0, 1, 2), weight=1, uniform="bento")

        # --- Row 0: 3-Column Bento Cards ---
        # Card 1: Workload & Quick Actions
        self.card_workload = GlassCard(self, corner_radius=22)
        self.card_workload.grid(row=0, column=0, sticky="nsew", padx=(4, 8), pady=(4, 12))

        top_row1 = ctk.CTkFrame(self.card_workload, fg_color="transparent")
        top_row1.pack(fill="x", padx=20, pady=(18, 8))

        ctk.CTkLabel(
            top_row1,
            text="Workload",
            font=ctk.CTkFont(family=GlassTheme.FONT_FAMILY, size=16, weight="bold"),
            text_color=GlassTheme.TEXT_PRIMARY,
        ).pack(side="left")

        today_str = datetime.now().strftime("%b %d")
        self.badge_date = ModernBadge(
            top_row1,
            text=f"Today • {today_str}",
            bg_color=GlassTheme.CARD_BG_SECONDARY,
            text_color=GlassTheme.TEXT_SECONDARY,
        )
        self.badge_date.pack(side="right")

        ctk.CTkLabel(
            self.card_workload,
            text="Quick-start recording, load saved .shj profiles, or jump straight into live automation.",
            font=ctk.CTkFont(family=GlassTheme.FONT_FAMILY, size=12),
            text_color=GlassTheme.TEXT_MUTED,
            wraplength=280,
            justify="left",
            anchor="w",
        ).pack(fill="x", padx=20, pady=(0, 14))

        # Mini step-activity bars (visual rhythm)
        bars_frame = ctk.CTkFrame(self.card_workload, fg_color=GlassTheme.CARD_BG_SECONDARY, corner_radius=14)
        bars_frame.pack(fill="x", padx=20, pady=(0, 14))
        bars_inner = ctk.CTkFrame(bars_frame, fg_color="transparent")
        bars_inner.pack(fill="x", padx=14, pady=12)
        bars_inner.grid_columnconfigure((0, 1, 2, 3, 4, 5, 6), weight=1)

        heights = [22, 38, 28, 52, 34, 44, 30]
        labels = ["M", "T", "W", "T", "F", "S", "S"]
        self._bar_widgets = []
        for idx, (h, day) in enumerate(zip(heights, labels)):
            col = ctk.CTkFrame(bars_inner, fg_color="transparent", height=64)
            col.grid(row=0, column=idx, sticky="s", padx=2)
            bar_color = GlassTheme.PILL_PRIMARY_BG if idx == 3 else GlassTheme.CARD_BORDER_LIGHT
            bar = ctk.CTkFrame(col, width=12, height=h, corner_radius=6, fg_color=bar_color)
            bar.pack(side="top", pady=(52 - h, 4))
            self._bar_widgets.append((bar, idx == 3))
            ctk.CTkLabel(
                col,
                text=day,
                font=ctk.CTkFont(family=GlassTheme.FONT_FAMILY, size=10),
                text_color=GlassTheme.TEXT_MUTED,
            ).pack(side="bottom")

        btn_row1 = ctk.CTkFrame(self.card_workload, fg_color="transparent")
        btn_row1.pack(fill="x", padx=20, pady=(0, 18))
        btn_row1.grid_columnconfigure((0, 1), weight=1)

        self.btn_quick_record = ctk.CTkButton(
            btn_row1,
            text="Record (F8)",
            height=36,
            corner_radius=18,
            fg_color=GlassTheme.PILL_PRIMARY_BG,
            text_color=GlassTheme.PILL_PRIMARY_TEXT,
            hover_color=GlassTheme.CARD_BG_HOVER,
            font=ctk.CTkFont(family=GlassTheme.FONT_FAMILY, size=12, weight="bold"),
            command=lambda: self.on_toggle_record() if self.on_toggle_record else None,
        )
        self.btn_quick_record.grid(row=0, column=0, sticky="ew", padx=(0, 6))

        self.btn_quick_open = ctk.CTkButton(
            btn_row1,
            text="Open .shj",
            height=36,
            corner_radius=18,
            fg_color=GlassTheme.CARD_BG_SECONDARY,
            text_color=GlassTheme.TEXT_PRIMARY,
            hover_color=GlassTheme.CARD_BG_HOVER,
            border_width=1,
            border_color=GlassTheme.CARD_BORDER,
            font=ctk.CTkFont(family=GlassTheme.FONT_FAMILY, size=12, weight="bold"),
            command=lambda: self.on_open_macro() if self.on_open_macro else None,
        )
        self.btn_quick_open.grid(row=0, column=1, sticky="ew", padx=(6, 0))

        # Card 2: Featured Active Macro Card
        self.card_active = GlassCard(self, corner_radius=22)
        self.card_active.grid(row=0, column=1, sticky="nsew", padx=8, pady=(4, 12))

        top_row2 = ctk.CTkFrame(self.card_active, fg_color="transparent")
        top_row2.pack(fill="x", padx=20, pady=(18, 6))

        ctk.CTkLabel(
            top_row2,
            text="Active Studio",
            font=ctk.CTkFont(family=GlassTheme.FONT_FAMILY, size=16, weight="bold"),
            text_color=GlassTheme.TEXT_PRIMARY,
        ).pack(side="left")

        self.badge_humanizer = ModernBadge(
            top_row2,
            text="Humanizer On",
            bg_color=GlassTheme.BG_SUCCESS_SUBTLE,
            text_color=GlassTheme.TEXT_SUCCESS,
        )
        self.badge_humanizer.pack(side="right")

        self.lbl_macro_title = ctk.CTkLabel(
            self.card_active,
            text="Untitled Macro",
            font=ctk.CTkFont(family=GlassTheme.FONT_FAMILY, size=16, weight="bold"),
            text_color=GlassTheme.TEXT_PRIMARY,
            wraplength=290,
            justify="left",
            anchor="w",
        )
        self.lbl_macro_title.pack(fill="x", padx=20, pady=(6, 2))

        self.lbl_macro_meta = ctk.CTkLabel(
            self.card_active,
            text="0 recorded steps • Ready for playback",
            font=ctk.CTkFont(family=GlassTheme.FONT_FAMILY, size=12),
            text_color=GlassTheme.TEXT_MUTED,
            anchor="w",
        )
        self.lbl_macro_meta.pack(fill="x", padx=20, pady=(0, 14))

        # Soft preview tile inside card
        preview_tile = ctk.CTkFrame(
            self.card_active,
            fg_color=GlassTheme.CARD_BG_SECONDARY,
            corner_radius=16,
            border_width=1,
            border_color=GlassTheme.CARD_BORDER,
        )
        preview_tile.pack(fill="x", padx=20, pady=(0, 16))

        pt_row = ctk.CTkFrame(preview_tile, fg_color="transparent")
        pt_row.pack(fill="x", padx=16, pady=14)

        self.lbl_step_big = ctk.CTkLabel(
            pt_row,
            text="0",
            font=ctk.CTkFont(family=GlassTheme.FONT_FAMILY, size=28, weight="bold"),
            text_color=GlassTheme.TEXT_PRIMARY,
        )
        self.lbl_step_big.pack(side="left")

        ctk.CTkLabel(
            pt_row,
            text="  steps\n  in timeline",
            font=ctk.CTkFont(family=GlassTheme.FONT_FAMILY, size=11),
            text_color=GlassTheme.TEXT_MUTED,
            justify="left",
        ).pack(side="left", padx=(4, 0))

        self.btn_go_builder = ctk.CTkButton(
            pt_row,
            text="Edit Steps →",
            height=30,
            width=100,
            corner_radius=15,
            fg_color=GlassTheme.CARD_BG,
            text_color=GlassTheme.TEXT_PRIMARY,
            hover_color=GlassTheme.CARD_BG_HOVER,
            border_width=1,
            border_color=GlassTheme.CARD_BORDER,
            font=ctk.CTkFont(family=GlassTheme.FONT_FAMILY, size=11, weight="bold"),
            command=lambda: self.on_open_builder() if self.on_open_builder else None,
        )
        self.btn_go_builder.pack(side="right")

        btn_row2 = ctk.CTkFrame(self.card_active, fg_color="transparent")
        btn_row2.pack(fill="x", padx=20, pady=(0, 18))
        btn_row2.grid_columnconfigure((0, 1), weight=1)

        self.btn_quick_play = ctk.CTkButton(
            btn_row2,
            text="Run Macro (F9)",
            height=36,
            corner_radius=18,
            fg_color=GlassTheme.PILL_PRIMARY_BG,
            text_color=GlassTheme.PILL_PRIMARY_TEXT,
            hover_color=GlassTheme.CARD_BG_HOVER,
            font=ctk.CTkFont(family=GlassTheme.FONT_FAMILY, size=12, weight="bold"),
            command=lambda: self.on_toggle_play() if self.on_toggle_play else None,
        )
        self.btn_quick_play.grid(row=0, column=0, sticky="ew", padx=(0, 6))

        self.btn_quick_ops = ctk.CTkButton(
            btn_row2,
            text="Operations Hub",
            height=36,
            corner_radius=18,
            fg_color=GlassTheme.CARD_BG_SECONDARY,
            text_color=GlassTheme.TEXT_PRIMARY,
            hover_color=GlassTheme.CARD_BG_HOVER,
            border_width=1,
            border_color=GlassTheme.CARD_BORDER,
            font=ctk.CTkFont(family=GlassTheme.FONT_FAMILY, size=12, weight="bold"),
            command=lambda: self.on_open_ops() if self.on_open_ops else None,
        )
        self.btn_quick_ops.grid(row=0, column=1, sticky="ew", padx=(6, 0))

        # Card 3: Deliverables / Dataset Gauges
        self.card_gauges = GlassCard(self, corner_radius=22)
        self.card_gauges.grid(row=0, column=2, sticky="nsew", padx=(8, 4), pady=(4, 12))

        top_row3 = ctk.CTkFrame(self.card_gauges, fg_color="transparent")
        top_row3.pack(fill="x", padx=20, pady=(18, 6))

        ctk.CTkLabel(
            top_row3,
            text="Dataset Progress",
            font=ctk.CTkFont(family=GlassTheme.FONT_FAMILY, size=16, weight="bold"),
            text_color=GlassTheme.TEXT_PRIMARY,
        ).pack(side="left")

        self.lbl_gauge_scope = ctk.CTkLabel(
            self.card_gauges,
            text="No dataset loaded",
            font=ctk.CTkFont(family=GlassTheme.FONT_FAMILY, size=12),
            text_color=GlassTheme.TEXT_MUTED,
            anchor="w",
        )
        self.lbl_gauge_scope.pack(fill="x", padx=20, pady=(0, 12))

        gauges_grid = ctk.CTkFrame(self.card_gauges, fg_color="transparent")
        gauges_grid.pack(fill="both", expand=True, padx=16, pady=(0, 18))
        gauges_grid.grid_columnconfigure((0, 1), weight=1)

        # Left Gauge: Completion
        g1_box = ctk.CTkFrame(gauges_grid, fg_color=GlassTheme.CARD_BG_SECONDARY, corner_radius=16)
        g1_box.grid(row=0, column=0, sticky="nsew", padx=(0, 6))

        self.lbl_gauge1_img = ctk.CTkLabel(g1_box, text="")
        self.lbl_gauge1_img.pack(pady=(14, 4))
        self.lbl_gauge1_pct = ctk.CTkLabel(
            g1_box,
            text="0%",
            font=ctk.CTkFont(family=GlassTheme.FONT_FAMILY, size=18, weight="bold"),
            text_color=GlassTheme.TEXT_PRIMARY,
        )
        self.lbl_gauge1_pct.pack()
        self.lbl_gauge1_sub = ctk.CTkLabel(
            g1_box,
            text="0 / 0 rows",
            font=ctk.CTkFont(family=GlassTheme.FONT_FAMILY, size=11),
            text_color=GlassTheme.TEXT_MUTED,
        )
        self.lbl_gauge1_sub.pack(pady=(0, 12))

        # Right Gauge: Pending / Ready
        g2_box = ctk.CTkFrame(gauges_grid, fg_color=GlassTheme.CARD_BG_SECONDARY, corner_radius=16)
        g2_box.grid(row=0, column=1, sticky="nsew", padx=(6, 0))

        self.lbl_gauge2_img = ctk.CTkLabel(g2_box, text="")
        self.lbl_gauge2_img.pack(pady=(14, 4))
        self.lbl_gauge2_pct = ctk.CTkLabel(
            g2_box,
            text="0",
            font=ctk.CTkFont(family=GlassTheme.FONT_FAMILY, size=18, weight="bold"),
            text_color=GlassTheme.TEXT_PRIMARY,
        )
        self.lbl_gauge2_pct.pack()
        self.lbl_gauge2_sub = ctk.CTkLabel(
            g2_box,
            text="pending rows",
            font=ctk.CTkFont(family=GlassTheme.FONT_FAMILY, size=11),
            text_color=GlassTheme.TEXT_MUTED,
        )
        self.lbl_gauge2_sub.pack(pady=(0, 12))

        # --- Row 1: Wide Card — Ballot Config & Saved Macros ---
        self.card_configs = GlassCard(self, corner_radius=22)
        self.card_configs.grid(row=1, column=0, columnspan=3, sticky="nsew", padx=4, pady=(4, 12))

        cfg_hdr = ctk.CTkFrame(self.card_configs, fg_color="transparent")
        cfg_hdr.pack(fill="x", padx=22, pady=(18, 10))

        ctk.CTkLabel(
            cfg_hdr,
            text="Saved Macro Profiles",
            font=ctk.CTkFont(family=GlassTheme.FONT_FAMILY, size=16, weight="bold"),
            text_color=GlassTheme.TEXT_PRIMARY,
        ).pack(side="left")

        self.lbl_cfg_count = ctk.CTkLabel(
            cfg_hdr,
            text="Ballot Config",
            font=ctk.CTkFont(family=GlassTheme.FONT_FAMILY, size=12),
            text_color=GlassTheme.TEXT_MUTED,
        )
        self.lbl_cfg_count.pack(side="right")

        self.configs_list_frame = ctk.CTkFrame(self.card_configs, fg_color="transparent")
        self.configs_list_frame.pack(fill="x", padx=18, pady=(0, 16))

        self._redraw_gauges()

    def _find_ballot_config_dir(self) -> str:
        candidates = [
            os.path.join(os.getcwd(), "Ballot Config"),
            os.path.join(os.path.dirname(sys.executable), "Ballot Config"),
            os.path.abspath(os.path.join(os.getcwd(), "..", "..", "Ballot Config")),
            os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "..", "Ballot Config")),
        ]
        for path in candidates:
            if os.path.isdir(path):
                return path
        return ""

    def _populate_recent_macros(self):
        for w in self.configs_list_frame.winfo_children():
            w.destroy()

        config_dir = self._find_ballot_config_dir()
        files = []
        if config_dir:
            files = sorted([f for f in os.listdir(config_dir) if f.lower().endswith(".shj")])[:8]

        self.lbl_cfg_count.configure(text=f"{len(files)} profiles" if files else "No .shj profiles found")

        if not files:
            ctk.CTkLabel(
                self.configs_list_frame,
                text="Save a macro or place .shj files in Ballot Config/ to quick-load them here.",
                font=ctk.CTkFont(family=GlassTheme.FONT_FAMILY, size=12),
                text_color=GlassTheme.TEXT_MUTED,
            ).pack(pady=16)
            return

        self.configs_list_frame.grid_columnconfigure((0, 1), weight=1, uniform="cfg")
        for idx, fname in enumerate(files):
            full_path = os.path.join(config_dir, fname)
            row = ctk.CTkFrame(
                self.configs_list_frame,
                fg_color=GlassTheme.CARD_BG_SECONDARY,
                corner_radius=14,
                height=44,
            )
            row.grid(row=idx // 2, column=idx % 2, sticky="ew", padx=4, pady=4)
            row.pack_propagate(False)

            display_name = fname[:-4].replace("_", " ")
            if len(display_name) > 28:
                display_name = display_name[:25] + "..."
            ctk.CTkLabel(
                row,
                text=display_name,
                font=ctk.CTkFont(family=GlassTheme.FONT_FAMILY, size=12, weight="bold"),
                text_color=GlassTheme.TEXT_PRIMARY,
                anchor="w",
            ).pack(side="left", padx=(14, 6))

            ModernBadge(
                row,
                text="Ready",
                bg_color=GlassTheme.BG_INFO_SUBTLE,
                text_color=GlassTheme.TEXT_INFO,
            ).pack(side="left", padx=2)

            ctk.CTkButton(
                row,
                text="Load",
                width=64,
                height=28,
                corner_radius=14,
                fg_color=GlassTheme.PILL_PRIMARY_BG,
                text_color=GlassTheme.PILL_PRIMARY_TEXT,
                hover_color=GlassTheme.CARD_BG_HOVER,
                font=ctk.CTkFont(family=GlassTheme.FONT_FAMILY, size=11, weight="bold"),
                command=lambda p=full_path: self._load_and_open(p),
            ).pack(side="right", padx=10)

    def _load_and_open(self, path: str):
        if self.on_load_macro_path:
            self.on_load_macro_path(path)
        if self.on_open_builder:
            self.on_open_builder()

    def _redraw_gauges(self):
        total = max(0, int(self._last_stats.get("total", 0)))
        done = max(0, int(self._last_stats.get("done", 0)))
        pending = max(0, int(self._last_stats.get("pending", 0)))

        pct_done = (done / total * 100.0) if total > 0 else 0.0
        pct_pend = (pending / total * 100.0) if total > 0 else 0.0

        track = GlassTheme.CARD_BORDER
        img1 = render_arc_gauge(pct_done, size=88, stroke=8, track_color=track, fill_color=GlassTheme.ACCENT_EMERALD)
        img2 = render_arc_gauge(pct_pend, size=88, stroke=8, track_color=track, fill_color=GlassTheme.ACCENT_BLUE)

        self.lbl_gauge1_img.configure(image=img1)
        self.lbl_gauge1_img._img_ref = img1
        self.lbl_gauge1_pct.configure(text=f"{int(round(pct_done))}%")
        self.lbl_gauge1_sub.configure(text=f"{done} / {total} rows")

        self.lbl_gauge2_img.configure(image=img2)
        self.lbl_gauge2_img._img_ref = img2
        self.lbl_gauge2_pct.configure(text=str(pending))
        self.lbl_gauge2_sub.configure(text="pending rows")

    def refresh_stats(
        self,
        macro_name: str = None,
        step_count: int = None,
        scope: str = None,
        total: int = None,
        done: int = None,
        pending: int = None,
        humanizer: bool = None,
    ):
        if macro_name is not None:
            self._last_stats["macro_name"] = macro_name
        if step_count is not None:
            self._last_stats["step_count"] = step_count
        if scope is not None:
            self._last_stats["scope"] = scope
        if total is not None:
            self._last_stats["total"] = total
        if done is not None:
            self._last_stats["done"] = done
        if pending is not None:
            self._last_stats["pending"] = pending
        if humanizer is not None:
            self._last_stats["humanizer"] = humanizer

        s = self._last_stats
        self.lbl_macro_title.configure(text=s["macro_name"])
        self.lbl_macro_meta.configure(text=f"{s['step_count']} recorded steps • Ready for playback")
        self.lbl_step_big.configure(text=str(s["step_count"]))
        self.lbl_gauge_scope.configure(text=s["scope"])

        if s["humanizer"]:
            self.badge_humanizer.configure(fg_color=GlassTheme.BG_SUCCESS_SUBTLE)
            self.badge_humanizer.set_text("Humanizer On", GlassTheme.TEXT_SUCCESS)
        else:
            self.badge_humanizer.configure(fg_color=GlassTheme.BG_WARN_SUBTLE)
            self.badge_humanizer.set_text("Direct Mode", GlassTheme.TEXT_WARN)

        self._redraw_gauges()

    def apply_theme(self):
        for bar, is_active in getattr(self, "_bar_widgets", []):
            bar.configure(fg_color=GlassTheme.PILL_PRIMARY_BG if is_active else GlassTheme.CARD_BORDER_LIGHT)
        self._redraw_gauges()
        self._populate_recent_macros()

