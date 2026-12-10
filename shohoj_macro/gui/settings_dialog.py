import customtkinter as ctk
import threading
import httpx
from typing import Callable
from shohoj_macro.gui.glass_theme import GlassTheme
from shohoj_macro.gui.icon_manager import IconManager
from shohoj_macro.core.settings_manager import SettingsManager
from shohoj_macro.version import (
    __app_name__,
    __version__,
    __edition__,
    __author__,
    __username__,
    __github__,
    __description__,
)


class SettingsDialog(ctk.CTkToplevel):
    """Enterprise Operation Settings modal — full-screen capable with sidebar navigation and large controls."""

    def __init__(self, master, current_settings: dict, on_save: Callable[[dict], None]):
        super().__init__(master)

        self.old_settings = dict(current_settings)
        self.on_save = on_save
        self.settings_mgr = SettingsManager()

        self.title("Operation Settings")
        screen_w = self.winfo_screenwidth()
        screen_h = self.winfo_screenheight()
        self.geometry(f"{screen_w}x{screen_h}+0+0")
        self.minsize(960, 640)
        self.configure(fg_color=GlassTheme.BG_DARK)
        self.resizable(True, True)
        self.attributes("-topmost", True)
        self.grab_set()
        self.after(20, self._maximize_window)

        self.grid_rowconfigure(1, weight=1)
        self.grid_columnconfigure(1, weight=1)

        # --- Top Header Bar ---
        header = ctk.CTkFrame(
            self,
            fg_color=GlassTheme.SURFACE_BASE,
            border_color=GlassTheme.CARD_BORDER,
            border_width=1,
            corner_radius=0,
            height=74,
        )
        header.grid(row=0, column=0, columnspan=2, sticky="ew")
        header.grid_propagate(False)

        header_inner = ctk.CTkFrame(header, fg_color="transparent")
        header_inner.pack(fill="both", expand=True, padx=26)

        ctk.CTkLabel(
            header_inner,
            text="",
            image=IconManager.get_icon("settings", color=GlassTheme.ACCENT_CYAN, size=(26, 26)),
        ).pack(side="left", padx=(0, 14))

        title_stack = ctk.CTkFrame(header_inner, fg_color="transparent")
        title_stack.pack(side="left", pady=12)
        ctk.CTkLabel(
            title_stack,
            text="Operation Settings",
            font=ctk.CTkFont(family=GlassTheme.FONT_FAMILY, size=20, weight="bold"),
            text_color=GlassTheme.TEXT_PRIMARY,
        ).pack(anchor="w")
        ctk.CTkLabel(
            title_stack,
            text="Configure AI vision, CAPTCHA solver, browser profiles, hotkeys & stealth",
            font=ctk.CTkFont(family=GlassTheme.FONT_FAMILY, size=13),
            text_color=GlassTheme.TEXT_MUTED,
        ).pack(anchor="w")

        # --- Left Navigation Sidebar ---
        self.sidebar = ctk.CTkFrame(
            self,
            width=260,
            fg_color=GlassTheme.SURFACE_BASE,
            border_color=GlassTheme.CARD_BORDER,
            border_width=1,
            corner_radius=0,
        )
        self.sidebar.grid(row=1, column=0, sticky="nsew")
        self.sidebar.grid_propagate(False)

        ctk.CTkLabel(
            self.sidebar,
            text="CATEGORIES",
            font=ctk.CTkFont(family=GlassTheme.FONT_FAMILY, size=12, weight="bold"),
            text_color=GlassTheme.TEXT_MUTED,
        ).pack(anchor="w", padx=22, pady=(22, 10))

        # --- Right Content Container ---
        self.content_host = ctk.CTkFrame(self, fg_color=GlassTheme.BG_DARK, corner_radius=0)
        self.content_host.grid(row=1, column=1, sticky="nsew", padx=0, pady=0)
        self.content_host.grid_rowconfigure(0, weight=1)
        self.content_host.grid_columnconfigure(0, weight=1)

        self._nav_buttons = {}
        self._tab_frames = {}
        self._active_tab = None

        nav_items = [
            ("ai", "AI & Vision", "ai"),
            ("captcha", "CAPTCHA Solver", "snip"),
            ("nst", "Proxy & Browser", "globe"),
            ("hotkeys", "Hotkeys & Stealth", "settings"),
            ("about", "About Studio", "about"),
        ]

        for key, label, icon_name in nav_items:
            frame = ctk.CTkScrollableFrame(
                self.content_host,
                fg_color="transparent",
                scrollbar_button_color=GlassTheme.CARD_BG_SECONDARY,
                scrollbar_button_hover_color=GlassTheme.CARD_BORDER_LIGHT,
            )
            frame.grid(row=0, column=0, sticky="nsew", padx=28, pady=22)
            self._tab_frames[key] = frame

            btn = ctk.CTkButton(
                self.sidebar,
                text=f"  {label}",
                image=IconManager.get_icon(icon_name, color=GlassTheme.TEXT_SECONDARY, size=(18, 18)),
                compound="left",
                anchor="w",
                height=48,
                corner_radius=10,
                fg_color="transparent",
                hover_color=GlassTheme.CARD_BG_SECONDARY,
                text_color=GlassTheme.TEXT_SECONDARY,
                font=ctk.CTkFont(family=GlassTheme.FONT_FAMILY, size=14, weight="bold"),
                command=lambda k=key: self._select_tab(k),
            )
            btn.pack(fill="x", padx=14, pady=4)
            self._nav_buttons[key] = (btn, icon_name)

        self.tab_ai = self._tab_frames["ai"]
        self.tab_captcha = self._tab_frames["captcha"]
        self.tab_nst = self._tab_frames["nst"]
        self.tab_hotkeys = self._tab_frames["hotkeys"]
        self.tab_about = self._tab_frames["about"]

        self._build_ai_tab()
        self._build_captcha_tab()
        self._build_nst_tab()
        self._build_hotkeys_tab()
        self._build_about_tab()

        self._select_tab("ai")

        # --- Bottom Footer Action Bar ---
        footer = ctk.CTkFrame(
            self,
            fg_color=GlassTheme.SURFACE_BASE,
            border_color=GlassTheme.CARD_BORDER,
            border_width=1,
            corner_radius=0,
            height=70,
        )
        footer.grid(row=2, column=0, columnspan=2, sticky="ew")
        footer.grid_propagate(False)

        self.btn_frame = ctk.CTkFrame(footer, fg_color="transparent")
        self.btn_frame.pack(fill="both", expand=True, padx=26)
        self.btn_frame.grid_columnconfigure(0, weight=1)
        self.btn_frame.grid_rowconfigure(0, weight=1)

        self.lbl_status = ctk.CTkLabel(
            self.btn_frame,
            text="",
            font=ctk.CTkFont(family=GlassTheme.FONT_FAMILY, size=14, weight="bold"),
            text_color=GlassTheme.ACCENT_EMERALD,
        )
        self.lbl_status.grid(row=0, column=0, sticky="w")

        ctk.CTkButton(
            self.btn_frame,
            text="Cancel",
            width=120,
            height=42,
            corner_radius=10,
            fg_color=GlassTheme.CARD_BG_SECONDARY,
            hover_color=GlassTheme.CARD_BG_HOVER,
            border_width=1,
            border_color=GlassTheme.CARD_BORDER,
            text_color=GlassTheme.TEXT_PRIMARY,
            font=ctk.CTkFont(family=GlassTheme.FONT_FAMILY, size=14),
            command=self.destroy,
        ).grid(row=0, column=1, padx=(0, 12))

        ctk.CTkButton(
            self.btn_frame,
            text="Save Settings",
            width=165,
            height=42,
            corner_radius=10,
            fg_color=GlassTheme.ACCENT_PRIMARY,
            hover_color="#2563EB",
            text_color="#FFFFFF",
            font=ctk.CTkFont(family=GlassTheme.FONT_FAMILY, size=14, weight="bold"),
            command=self._save_settings,
        ).grid(row=0, column=2)

    def _maximize_window(self):
        try:
            self.state("zoomed")
        except Exception:
            pass

    def _select_tab(self, key: str):
        self._active_tab = key
        for k, frame in self._tab_frames.items():
            if k == key:
                frame.grid(row=0, column=0, sticky="nsew", padx=28, pady=22)
            else:
                frame.grid_remove()
        for k, (btn, icon_name) in self._nav_buttons.items():
            if k == key:
                btn.configure(
                    fg_color=GlassTheme.CARD_BG_SECONDARY,
                    text_color=GlassTheme.ACCENT_CYAN,
                    image=IconManager.get_icon(icon_name, color=GlassTheme.ACCENT_CYAN, size=(18, 18)),
                )
            else:
                btn.configure(
                    fg_color="transparent",
                    text_color=GlassTheme.TEXT_SECONDARY,
                    image=IconManager.get_icon(icon_name, color=GlassTheme.TEXT_SECONDARY, size=(18, 18)),
                )

    def _create_section_card(self, parent, title: str, subtitle: str = None) -> ctk.CTkFrame:
        card = ctk.CTkFrame(
            parent,
            fg_color=GlassTheme.CARD_BG,
            border_color=GlassTheme.CARD_BORDER,
            border_width=1,
            corner_radius=14,
        )
        card.pack(fill="x", padx=6, pady=(0, 18))

        header = ctk.CTkFrame(card, fg_color="transparent")
        header.pack(fill="x", padx=24, pady=(20, 8))
        ctk.CTkLabel(
            header,
            text=title,
            font=ctk.CTkFont(family=GlassTheme.FONT_FAMILY, size=16, weight="bold"),
            text_color=GlassTheme.TEXT_PRIMARY,
        ).pack(anchor="w")
        if subtitle:
            ctk.CTkLabel(
                header,
                text=subtitle,
                font=ctk.CTkFont(family=GlassTheme.FONT_FAMILY, size=13),
                text_color=GlassTheme.TEXT_MUTED,
            ).pack(anchor="w", pady=(3, 0))

        body = ctk.CTkFrame(card, fg_color="transparent")
        body.pack(fill="x", padx=24, pady=(8, 22))
        return body

    def _toggle_entry_visibility(self, entry: ctk.CTkEntry):
        current = entry.cget("show")
        entry.configure(show="" if current == "*" else "*")

    def _build_about_tab(self):
        card = ctk.CTkFrame(
            self.tab_about,
            fg_color=GlassTheme.CARD_BG,
            border_color=GlassTheme.CARD_BORDER,
            border_width=1,
            corner_radius=14,
        )
        card.pack(fill="both", expand=True, padx=6, pady=(0, 12))

        title_row = ctk.CTkFrame(card, fg_color="transparent")
        title_row.pack(pady=(34, 6))
        ctk.CTkLabel(
            title_row,
            text="",
            image=IconManager.get_icon("logo", color=GlassTheme.ACCENT_CYAN, size=(34, 34)),
        ).pack(side="left", padx=(0, 10))
        ctk.CTkLabel(
            title_row,
            text=__app_name__,
            font=ctk.CTkFont(family=GlassTheme.FONT_FAMILY, size=24, weight="bold"),
            text_color=GlassTheme.TEXT_PRIMARY,
        ).pack(side="left")

        ctk.CTkLabel(
            card,
            text=f"Version {__version__} ({__edition__})",
            font=ctk.CTkFont(family=GlassTheme.FONT_FAMILY, size=14, weight="bold"),
            text_color=GlassTheme.TEXT_SUCCESS,
        ).pack(pady=(0, 16))

        ctk.CTkLabel(
            card,
            text=__description__,
            font=ctk.CTkFont(family=GlassTheme.FONT_FAMILY, size=14),
            text_color=GlassTheme.TEXT_SECONDARY,
            wraplength=680,
            justify="center",
        ).pack(padx=32, pady=(0, 24))

        dev_box = ctk.CTkFrame(
            card,
            fg_color=GlassTheme.CARD_BG_SECONDARY,
            border_color=GlassTheme.CARD_BORDER,
            border_width=1,
            corner_radius=12,
        )
        dev_box.pack(fill="x", padx=32, pady=(10, 28))

        ctk.CTkLabel(
            dev_box,
            text="Lead Architect & Developer",
            font=ctk.CTkFont(family=GlassTheme.FONT_FAMILY, size=12, weight="bold"),
            text_color=GlassTheme.TEXT_MUTED,
        ).pack(anchor="w", padx=18, pady=(14, 4))

        ctk.CTkLabel(
            dev_box,
            text=f"{__author__} ({__username__})",
            font=ctk.CTkFont(family=GlassTheme.FONT_FAMILY, size=16, weight="bold"),
            text_color=GlassTheme.ACCENT_PRIMARY,
        ).pack(anchor="w", padx=18, pady=(0, 4))

        ctk.CTkLabel(
            dev_box,
            text=f"GitHub: {__github__}",
            font=ctk.CTkFont(family=GlassTheme.FONT_FAMILY, size=13),
            text_color=GlassTheme.TEXT_SECONDARY,
        ).pack(anchor="w", padx=18, pady=(0, 16))

        ui_box = ctk.CTkFrame(
            card,
            fg_color=GlassTheme.CARD_BG_SECONDARY,
            border_color=GlassTheme.CARD_BORDER,
            border_width=1,
            corner_radius=12,
        )
        ui_box.pack(fill="x", padx=32, pady=(0, 28))

        ctk.CTkLabel(
            ui_box,
            text="UI Design By",
            font=ctk.CTkFont(family=GlassTheme.FONT_FAMILY, size=12, weight="bold"),
            text_color=GlassTheme.TEXT_MUTED,
        ).pack(anchor="w", padx=18, pady=(14, 4))

        ctk.CTkLabel(
            ui_box,
            text="Raihan Hasan",
            font=ctk.CTkFont(family=GlassTheme.FONT_FAMILY, size=16, weight="bold"),
            text_color=GlassTheme.ACCENT_CYAN,
        ).pack(anchor="w", padx=18, pady=(0, 16))

    def _build_ai_tab(self):
        auth_body = self._create_section_card(
            self.tab_ai,
            "OpenRouter Authentication",
            "Used for AI Co-Pilot macro generation and visual CAPTCHA reasoning.",
        )

        ctk.CTkLabel(
            auth_body,
            text="OpenRouter API Key",
            font=ctk.CTkFont(family=GlassTheme.FONT_FAMILY, size=14, weight="bold"),
            text_color=GlassTheme.TEXT_SECONDARY,
        ).pack(anchor="w", pady=(0, 8))

        api_frame = ctk.CTkFrame(auth_body, fg_color="transparent")
        api_frame.pack(fill="x")

        self.entry_api_key = ctk.CTkEntry(
            api_frame,
            show="*",
            height=42,
            font=ctk.CTkFont(family=GlassTheme.FONT_FAMILY, size=14),
            fg_color=GlassTheme.CARD_BG_SECONDARY,
            border_color=GlassTheme.CARD_BORDER,
            placeholder_text="sk-or-v1-...",
        )
        self.entry_api_key.pack(side="left", fill="x", expand=True)
        self.entry_api_key.insert(0, self.settings_mgr.get("ai", "openrouter_api_key", ""))

        ctk.CTkButton(
            api_frame,
            text="",
            image=IconManager.get_icon("toggle", color=GlassTheme.TEXT_SECONDARY, size=(18, 18)),
            width=42,
            height=42,
            corner_radius=10,
            fg_color=GlassTheme.CARD_BG_SECONDARY,
            hover_color=GlassTheme.CARD_BG_HOVER,
            border_width=1,
            border_color=GlassTheme.CARD_BORDER,
            command=lambda: self._toggle_entry_visibility(self.entry_api_key),
        ).pack(side="left", padx=(8, 0))

        self.btn_test_ai = ctk.CTkButton(
            api_frame,
            text="Test Key",
            width=105,
            height=42,
            corner_radius=10,
            fg_color=GlassTheme.ACCENT_PRIMARY,
            hover_color="#2563EB",
            text_color="#FFFFFF",
            font=ctk.CTkFont(family=GlassTheme.FONT_FAMILY, size=14, weight="bold"),
            command=self._test_ai_connection,
        )
        self.btn_test_ai.pack(side="right", padx=(8, 0))

        model_body = self._create_section_card(
            self.tab_ai,
            "Vision AI Model",
            "Select a multimodal model for screen inspection and element matching.",
        )

        lbl_model_frame = ctk.CTkFrame(model_body, fg_color="transparent")
        lbl_model_frame.pack(fill="x", pady=(0, 8))
        ctk.CTkLabel(
            lbl_model_frame,
            text="Active Model ID",
            font=ctk.CTkFont(family=GlassTheme.FONT_FAMILY, size=14, weight="bold"),
            text_color=GlassTheme.TEXT_SECONDARY,
        ).pack(side="left")

        self.btn_fetch_models = ctk.CTkButton(
            lbl_model_frame,
            text="Fetch Live Models",
            width=155,
            height=32,
            corner_radius=8,
            fg_color=GlassTheme.CARD_BG_SECONDARY,
            hover_color=GlassTheme.CARD_BG_HOVER,
            border_width=1,
            border_color=GlassTheme.CARD_BORDER,
            text_color=GlassTheme.ACCENT_CYAN,
            font=ctk.CTkFont(family=GlassTheme.FONT_FAMILY, size=13, weight="bold"),
            command=self._fetch_models_async,
        )
        self.btn_fetch_models.pack(side="right")

        model_frame = ctk.CTkFrame(model_body, fg_color="transparent")
        model_frame.pack(fill="x")

        default_model = self.settings_mgr.get("ai", "model", "google/gemini-flash-1.5")
        self.cmb_model = ctk.CTkComboBox(
            model_frame,
            height=42,
            font=ctk.CTkFont(family=GlassTheme.FONT_FAMILY, size=14),
            fg_color=GlassTheme.CARD_BG_SECONDARY,
            border_color=GlassTheme.CARD_BORDER,
            button_color=GlassTheme.CARD_BG_ELEVATED,
            values=[default_model, "meta-llama/llama-3.2-90b-vision-instruct"],
            dropdown_font=ctk.CTkFont(family=GlassTheme.FONT_FAMILY, size=13),
        )
        self.cmb_model.pack(side="left", fill="x", expand=True)
        self.cmb_model.set(default_model)

        self.btn_test_model = ctk.CTkButton(
            model_frame,
            text="Test Model",
            width=118,
            height=42,
            corner_radius=10,
            fg_color=GlassTheme.ACCENT_PRIMARY,
            hover_color="#2563EB",
            text_color="#FFFFFF",
            font=ctk.CTkFont(family=GlassTheme.FONT_FAMILY, size=14, weight="bold"),
            command=self._test_model_connection,
        )
        self.btn_test_model.pack(side="right", padx=(8, 0))

    def _test_ai_connection(self):
        self.btn_test_ai.configure(text="...", state="disabled")
        threading.Thread(target=self._test_ai_worker, daemon=True).start()

    def _test_ai_worker(self):
        try:
            headers = {"Authorization": f"Bearer {self.entry_api_key.get()}"}
            resp = httpx.get("https://openrouter.ai/api/v1/auth/key", headers=headers, timeout=10.0)
            if resp.status_code == 200:
                self.after(0, lambda: self.btn_test_ai.configure(text="OK", fg_color="#143A22", text_color=GlassTheme.ACCENT_EMERALD))
            else:
                self.after(0, lambda: self.btn_test_ai.configure(text="FAIL", fg_color="#3A181C", text_color=GlassTheme.ACCENT_RED))
        except Exception:
            self.after(0, lambda: self.btn_test_ai.configure(text="ERR", fg_color="#3A181C", text_color=GlassTheme.ACCENT_RED))

        self.after(3000, lambda: self.btn_test_ai.configure(text="Test Key", fg_color=GlassTheme.ACCENT_PRIMARY, text_color="#FFFFFF", state="normal"))

    def _test_model_connection(self):
        self.btn_test_model.configure(text="...", state="disabled")
        threading.Thread(target=self._test_model_worker, daemon=True).start()

    def _test_model_worker(self):
        try:
            headers = {
                "Authorization": f"Bearer {self.entry_api_key.get()}",
                "Content-Type": "application/json",
                "HTTP-Referer": "https://shohojmacro.com",
                "X-Title": "Shohoj Macro"
            }
            payload = {
                "model": self.cmb_model.get(),
                "messages": [{"role": "user", "content": "hi"}]
            }
            resp = httpx.post("https://openrouter.ai/api/v1/chat/completions", headers=headers, json=payload, timeout=15.0)
            if resp.status_code == 200:
                self.after(0, lambda: self.btn_test_model.configure(text="OK", fg_color="#143A22", text_color=GlassTheme.ACCENT_EMERALD))
            else:
                print(f"[Model Test Failed] HTTP {resp.status_code}: {resp.text}")
                self.after(0, lambda: self.btn_test_model.configure(text="FAIL", fg_color="#3A181C", text_color=GlassTheme.ACCENT_RED))
        except Exception:
            self.after(0, lambda: self.btn_test_model.configure(text="ERR", fg_color="#3A181C", text_color=GlassTheme.ACCENT_RED))

        self.after(3000, lambda: self.btn_test_model.configure(text="Test Model", fg_color=GlassTheme.ACCENT_PRIMARY, text_color="#FFFFFF", state="normal"))

    def _fetch_models_async(self):
        self.btn_fetch_models.configure(text="Fetching...", state="disabled")
        threading.Thread(target=self._fetch_models_worker, daemon=True).start()

    def _fetch_models_worker(self):
        try:
            resp = httpx.get("https://openrouter.ai/api/v1/models", timeout=10.0)
            if resp.status_code == 200:
                models = resp.json().get("data", [])
                model_ids = [m["id"] for m in models if "vision" in m.get("architecture", {}).get("modality", "") or "vision" in m["id"] or "gemini" in m["id"]]
                if not model_ids:
                    model_ids = [m["id"] for m in models]
                model_ids.sort()
                self.after(0, lambda: self.cmb_model.configure(values=model_ids))
                self.after(0, lambda: self.btn_fetch_models.configure(text="Fetched!", text_color=GlassTheme.ACCENT_EMERALD))
            else:
                self.after(0, lambda: self.btn_fetch_models.configure(text="Error fetching", text_color=GlassTheme.ACCENT_RED))
        except Exception:
            self.after(0, lambda: self.btn_fetch_models.configure(text="Network Error", text_color=GlassTheme.ACCENT_RED))

        self.after(2000, lambda: self.btn_fetch_models.configure(text="Fetch Live Models", state="normal", text_color=GlassTheme.ACCENT_CYAN))

    def _build_captcha_tab(self):
        retry_body = self._create_section_card(
            self.tab_captcha,
            "Solver Retry Policy",
            "Maximum verification rounds before handing control back.",
        )

        row = ctk.CTkFrame(retry_body, fg_color="transparent")
        row.pack(fill="x")
        ctk.CTkLabel(
            row,
            text="Max AI Solver Retry Rounds",
            font=ctk.CTkFont(family=GlassTheme.FONT_FAMILY, size=14, weight="bold"),
            text_color=GlassTheme.TEXT_SECONDARY,
        ).pack(side="left")
        self.entry_rounds = ctk.CTkEntry(
            row,
            width=110,
            height=40,
            justify="center",
            font=ctk.CTkFont(family=GlassTheme.FONT_FAMILY, size=14),
            fg_color=GlassTheme.CARD_BG_SECONDARY,
            border_color=GlassTheme.CARD_BORDER,
        )
        self.entry_rounds.pack(side="right")
        self.entry_rounds.insert(0, str(self.settings_mgr.get("captcha", "max_retry_rounds", 4)))

        prompt_body = self._create_section_card(
            self.tab_captcha,
            "ReCAPTCHA Vision Prompt",
            "Use {instruction} as the placeholder for the challenge text.",
        )
        self.txt_prompt = ctk.CTkTextbox(
            prompt_body,
            height=300,
            fg_color=GlassTheme.CARD_BG_SECONDARY,
            border_color=GlassTheme.CARD_BORDER,
            border_width=1,
            corner_radius=10,
            font=ctk.CTkFont(family=GlassTheme.FONT_FAMILY, size=14),
        )
        self.txt_prompt.pack(fill="both", expand=True)
        self.txt_prompt.insert("0.0", self.settings_mgr.get("captcha", "custom_prompt", ""))

    def _build_nst_tab(self):
        conn_body = self._create_section_card(
            self.tab_nst,
            "NST Browser Connection",
            "Configure local API endpoint and profile lookup column.",
        )

        ctk.CTkLabel(
            conn_body,
            text="NST Browser API Key",
            font=ctk.CTkFont(family=GlassTheme.FONT_FAMILY, size=14, weight="bold"),
            text_color=GlassTheme.TEXT_SECONDARY,
        ).pack(anchor="w", pady=(0, 6))
        key_row = ctk.CTkFrame(conn_body, fg_color="transparent")
        key_row.pack(fill="x", pady=(0, 14))
        self.entry_nst_key = ctk.CTkEntry(
            key_row,
            show="*",
            height=42,
            font=ctk.CTkFont(family=GlassTheme.FONT_FAMILY, size=14),
            fg_color=GlassTheme.CARD_BG_SECONDARY,
            border_color=GlassTheme.CARD_BORDER,
        )
        self.entry_nst_key.pack(side="left", fill="x", expand=True)
        self.entry_nst_key.insert(0, self.settings_mgr.get("nst", "api_key", ""))
        ctk.CTkButton(
            key_row,
            text="",
            image=IconManager.get_icon("toggle", color=GlassTheme.TEXT_SECONDARY, size=(18, 18)),
            width=42,
            height=42,
            corner_radius=10,
            fg_color=GlassTheme.CARD_BG_SECONDARY,
            hover_color=GlassTheme.CARD_BG_HOVER,
            border_width=1,
            border_color=GlassTheme.CARD_BORDER,
            command=lambda: self._toggle_entry_visibility(self.entry_nst_key),
        ).pack(side="right", padx=(8, 0))

        ctk.CTkLabel(
            conn_body,
            text="NST Local Endpoint URL",
            font=ctk.CTkFont(family=GlassTheme.FONT_FAMILY, size=14, weight="bold"),
            text_color=GlassTheme.TEXT_SECONDARY,
        ).pack(anchor="w", pady=(0, 6))
        self.entry_nst_url = ctk.CTkEntry(
            conn_body,
            height=42,
            font=ctk.CTkFont(family=GlassTheme.FONT_FAMILY, size=14),
            fg_color=GlassTheme.CARD_BG_SECONDARY,
            border_color=GlassTheme.CARD_BORDER,
        )
        self.entry_nst_url.pack(fill="x", pady=(0, 14))
        self.entry_nst_url.insert(0, self.settings_mgr.get("nst", "local_url", "http://localhost:8848"))

        ctk.CTkLabel(
            conn_body,
            text="Default Profile Search Column Header (e.g. Email)",
            font=ctk.CTkFont(family=GlassTheme.FONT_FAMILY, size=14, weight="bold"),
            text_color=GlassTheme.TEXT_SECONDARY,
        ).pack(anchor="w", pady=(0, 6))
        self.entry_nst_col = ctk.CTkEntry(
            conn_body,
            height=42,
            font=ctk.CTkFont(family=GlassTheme.FONT_FAMILY, size=14),
            fg_color=GlassTheme.CARD_BG_SECONDARY,
            border_color=GlassTheme.CARD_BORDER,
            placeholder_text="Email",
        )
        self.entry_nst_col.pack(fill="x", pady=(0, 16))
        self.entry_nst_col.insert(0, self.settings_mgr.get("nst", "profile_column", "Email"))

        self.btn_test_nst = ctk.CTkButton(
            conn_body,
            text="⚡ Test NST API Connection",
            command=self._test_nst_connection,
            fg_color=GlassTheme.CARD_BG_SECONDARY,
            hover_color=GlassTheme.CARD_BG_HOVER,
            border_width=1,
            border_color=GlassTheme.CARD_BORDER,
            text_color=GlassTheme.ACCENT_CYAN,
            height=42,
            width=230,
            corner_radius=10,
            font=ctk.CTkFont(family=GlassTheme.FONT_FAMILY, size=14, weight="bold"),
        )
        self.btn_test_nst.pack(anchor="w")

        beh_body = self._create_section_card(
            self.tab_nst,
            "Profile Automation Behavior",
            "Control fallback handling and profile cleanup after each row.",
        )

        fallback_val = self.settings_mgr.get("nst", "enable_gui_fallback", True)
        self.chk_fallback = ctk.CTkSwitch(
            beh_body,
            text="Enable GUI Visual Fallback (if NST API fails)",
            font=ctk.CTkFont(family=GlassTheme.FONT_FAMILY, size=14),
            switch_width=48,
            switch_height=24,
        )
        self.chk_fallback.pack(anchor="w", pady=(0, 12))
        if fallback_val:
            self.chk_fallback.select()
        else:
            self.chk_fallback.deselect()

        close_val = self.settings_mgr.get("nst", "auto_close_profile", True)
        self.chk_autoclose = ctk.CTkSwitch(
            beh_body,
            text="Auto-Close Profile on Row Completion",
            font=ctk.CTkFont(family=GlassTheme.FONT_FAMILY, size=14),
            switch_width=48,
            switch_height=24,
        )
        self.chk_autoclose.pack(anchor="w")
        if close_val:
            self.chk_autoclose.select()
        else:
            self.chk_autoclose.deselect()

    def _test_nst_connection(self):
        import requests
        from tkinter import messagebox
        url = self.entry_nst_url.get().strip().rstrip("/")
        api_key = self.entry_nst_key.get().strip()

        if not url.endswith("/api/v2") and not url.endswith("/api/v1"):
            target_url = f"{url}/api/v2/profiles?s=test"
        else:
            target_url = f"{url}/profiles?s=test"

        headers = {"x-api-key": api_key} if api_key else {}
        try:
            res = requests.get(target_url, headers=headers, timeout=3)
            if res.ok:
                messagebox.showinfo("NST API Test", f"✅ Successfully connected to NST Local API!\nResponse status: {res.status_code}")
            else:
                messagebox.showwarning("NST API Warning", f"⚠️ Reached NST server but received status {res.status_code}:\n{res.text[:200]}")
        except Exception as e:
            messagebox.showerror("NST API Connection Error", f"❌ Cannot connect to NST Local API at '{url}'.\n\nError: {e}\n\nPlease check if NST Browser is running.")

    def _build_hotkeys_tab(self):
        hk_body = self._create_section_card(
            self.tab_hotkeys,
            "Global Hotkeys",
            "System-wide keyboard shortcuts for recording, playback, and emergency stop.",
        )

        def _hotkey_row(label_text: str, default_key: str) -> ctk.CTkEntry:
            row = ctk.CTkFrame(hk_body, fg_color="transparent")
            row.pack(fill="x", pady=6)
            ctk.CTkLabel(
                row,
                text=label_text,
                font=ctk.CTkFont(family=GlassTheme.FONT_FAMILY, size=14),
                text_color=GlassTheme.TEXT_SECONDARY,
            ).pack(side="left")
            ent = ctk.CTkEntry(
                row,
                width=140,
                height=38,
                justify="center",
                font=ctk.CTkFont(family=GlassTheme.FONT_FAMILY, size=14),
                fg_color=GlassTheme.CARD_BG_SECONDARY,
                border_color=GlassTheme.CARD_BORDER,
            )
            ent.insert(0, default_key)
            ent.pack(side="right")
            return ent

        self.ent_rec_key = _hotkey_row("Record / Stop Hotkey", self.old_settings.get("record_hotkey", "<f8>"))
        self.ent_play_key = _hotkey_row("Play / Pause Hotkey", self.old_settings.get("play_hotkey", "<f9>"))
        self.ent_stop_key = _hotkey_row("Emergency Kill Switch", self.old_settings.get("stop_hotkey", "<f10>"))

        stealth_body = self._create_section_card(
            self.tab_hotkeys,
            "StealthCore & Humanizer Physics",
            "Tune natural cursor trajectories, fatigue simulation, and input shielding.",
        )

        self.chk_humanizer = ctk.CTkCheckBox(
            stealth_body,
            text="Enable WindMouse & Natural Bézier Curves",
            font=ctk.CTkFont(family=GlassTheme.FONT_FAMILY, size=14),
            checkbox_width=24,
            checkbox_height=24,
        )
        if self.old_settings.get("humanizer_enabled", True):
            self.chk_humanizer.select()
        self.chk_humanizer.pack(anchor="w", pady=6)

        self.chk_biorhythm = ctk.CTkCheckBox(
            stealth_body,
            text="Enable Bio-Rhythm Fatigue",
            font=ctk.CTkFont(family=GlassTheme.FONT_FAMILY, size=14),
            checkbox_width=24,
            checkbox_height=24,
        )
        if self.old_settings.get("bio_rhythm_enabled", True):
            self.chk_biorhythm.select()
        self.chk_biorhythm.pack(anchor="w", pady=6)

        self.chk_block_input = ctk.CTkCheckBox(
            stealth_body,
            text="Shield Physical Input during Playback",
            font=ctk.CTkFont(family=GlassTheme.FONT_FAMILY, size=14),
            checkbox_width=24,
            checkbox_height=24,
        )
        if self.old_settings.get("block_physical_input", False):
            self.chk_block_input.select()
        self.chk_block_input.pack(anchor="w", pady=6)

        speed_hdr = ctk.CTkFrame(stealth_body, fg_color="transparent")
        speed_hdr.pack(fill="x", pady=(16, 6))
        ctk.CTkLabel(
            speed_hdr,
            text="Humanizer Speed Multiplier",
            font=ctk.CTkFont(family=GlassTheme.FONT_FAMILY, size=14, weight="bold"),
            text_color=GlassTheme.TEXT_SECONDARY,
        ).pack(side="left")

        current_speed = self.settings_mgr.get("ai", "humanizer_speed_multiplier", 1.0)
        self.lbl_speed_val = ctk.CTkLabel(
            speed_hdr,
            text=f"{current_speed}x",
            width=60,
            height=28,
            corner_radius=8,
            fg_color=GlassTheme.CARD_BG_SECONDARY,
            text_color=GlassTheme.ACCENT_CYAN,
            font=ctk.CTkFont(family=GlassTheme.FONT_FAMILY, size=13, weight="bold"),
        )
        self.lbl_speed_val.pack(side="right")

        self.slider_speed = ctk.CTkSlider(
            stealth_body,
            from_=0.1,
            to=3.0,
            height=22,
            number_of_steps=29,
            command=lambda v: self.lbl_speed_val.configure(text=f"{v:.1f}x"),
        )
        self.slider_speed.pack(fill="x", pady=(4, 6))
        self.slider_speed.set(current_speed)

    def _save_settings(self):
        try:
            rounds = int(self.entry_rounds.get())
        except ValueError:
            rounds = 4

        self.settings_mgr.update_category("ai", {
            "openrouter_api_key": self.entry_api_key.get(),
            "model": self.cmb_model.get(),
            "humanizer_speed_multiplier": round(self.slider_speed.get(), 1)
        })

        self.settings_mgr.update_category("captcha", {
            "max_retry_rounds": rounds,
            "custom_prompt": self.txt_prompt.get("0.0", "end").strip()
        })

        self.settings_mgr.update_category("nst", {
            "api_key": self.entry_nst_key.get().strip(),
            "local_url": self.entry_nst_url.get().strip(),
            "profile_column": self.entry_nst_col.get().strip(),
            "enable_gui_fallback": bool(self.chk_fallback.get()),
            "auto_close_profile": bool(self.chk_autoclose.get())
        })
        self.settings_mgr.save()

        self.old_settings["record_hotkey"] = self.ent_rec_key.get()
        self.old_settings["play_hotkey"] = self.ent_play_key.get()
        self.old_settings["stop_hotkey"] = self.ent_stop_key.get()
        self.old_settings["humanizer_enabled"] = bool(self.chk_humanizer.get())
        self.old_settings["bio_rhythm_enabled"] = bool(self.chk_biorhythm.get())
        self.old_settings["block_physical_input"] = bool(self.chk_block_input.get())

        if self.on_save:
            self.on_save(self.old_settings)

        self.lbl_status.configure(text="✓ Settings Saved!")
        self.after(900, self.destroy)
