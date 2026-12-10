"""
Dynamic High-DPI Vector Icon Manager for Shohoj Macro
Renders crisp anti-aliased SVG-quality icons using Pillow supersampling for CTk widgets.
"""

import os
import sys
import math
from typing import Dict, Tuple, Optional
from PIL import Image, ImageDraw, ImageFont
import customtkinter as ctk

from shohoj_macro.gui.glass_theme import GlassTheme


def _resolve_material_font_path() -> Optional[str]:
    candidates = []
    if getattr(sys, "frozen", False) and hasattr(sys, "_MEIPASS"):
        candidates.append(os.path.join(sys._MEIPASS, "assets", "MaterialSymbolsRounded.ttf"))
    root_dir = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
    candidates.append(os.path.join(root_dir, "assets", "MaterialSymbolsRounded.ttf"))
    candidates.append(os.path.join(os.getcwd(), "assets", "MaterialSymbolsRounded.ttf"))
    for path in candidates:
        if os.path.isfile(path):
            return path
    return None


class IconManager:
    """Provides crisp, cached Material Symbols Rounded CTkImage icons with dynamic color tinting."""
    
    _cache: Dict[Tuple[str, str, Tuple[int, int]], ctk.CTkImage] = {}
    _material_font: Optional[ImageFont.FreeTypeFont] = None
    _font_checked: bool = False

    _MATERIAL_CODEPOINTS: Dict[str, str] = {
        "logo": "\uea0b",        # bolt
        "builder": "\uf8cd",     # build
        "operations": "\ueb9b",  # rocket_launch
        "ai": "\ue65f",          # auto_awesome
        "open": "\ue2c8",        # folder_open
        "save": "\ue161",        # save
        "export": "\ue9fc",      # upload_file
        "updates": "\uf2cd",     # system_update
        "settings": "\ue8b8",    # settings
        "about": "\ue88e",       # info
        "record": "\ue061",      # fiber_manual_record
        "play": "\ue037",        # play_arrow
        "pause": "\ue034",       # pause
        "stop": "\ue047",        # stop
        "snip": "\ue3c2",        # crop_free
        "add": "\ue145",         # add
        "edit": "\uf097",        # edit
        "duplicate": "\ue14d",   # content_copy
        "toggle": "\ue8f4",      # visibility
        "delete": "\ue92e",      # delete
        "clear": "\ue0b8",       # clear_all
        "up": "\ue316",          # keyboard_arrow_up
        "down": "\ue313",        # keyboard_arrow_down
        "more": "\ue5d3",        # more_horiz
        "link": "\ue80b",        # public
        "globe": "\ue80b",       # public
        "logs": "\ueb8e",        # terminal
        "bolt": "\uea0b",        # bolt
        "shield": "\ue9e0",      # shield
        "table": "\ue265",       # table_chart
        "sun": "\ue518",         # light_mode
        "moon": "\ue51c",        # dark_mode
        "filter": "\ue152",      # filter_list
    }

    @classmethod
    def _get_material_font(cls) -> Optional[ImageFont.FreeTypeFont]:
        if not cls._font_checked:
            cls._font_checked = True
            font_path = _resolve_material_font_path()
            if font_path:
                try:
                    cls._material_font = ImageFont.truetype(font_path, 80)
                except Exception:
                    cls._material_font = None
        return cls._material_font

    @classmethod
    def get_icon(cls, name: str, color: str = None, size: Tuple[int, int] = (18, 18)) -> ctk.CTkImage:
        """Returns a cached, high-DPI Material You CTkImage icon with requested color tint."""
        if color is None:
            color = GlassTheme.TEXT_SECONDARY

        cache_key = (name, color.lower(), size)
        if cache_key in cls._cache:
            return cls._cache[cache_key]

        # Generate smooth 96x96 master image, then resize with LANCZOS to target size
        master_size = 96
        img = Image.new("RGBA", (master_size, master_size), (0, 0, 0, 0))
        draw = ImageDraw.Draw(img)

        m_font = cls._get_material_font()
        glyph = cls._MATERIAL_CODEPOINTS.get(name)
        if m_font is not None and glyph is not None:
            draw.text((master_size // 2, master_size // 2), glyph, font=m_font, fill=color, anchor="mm")
        else:
            generator = cls._GENERATORS.get(name, cls._draw_fallback)
            generator(draw, master_size, master_size, color)

        # Downsample with highest-quality anti-aliasing filter
        # CTkImage handles High-DPI screen scaling automatically when passed high-res image
        icon_img = img.resize((size[0] * 2, size[1] * 2), Image.Resampling.LANCZOS)
        ctk_image = ctk.CTkImage(light_image=icon_img, dark_image=icon_img, size=size)
        cls._cache[cache_key] = ctk_image
        return ctk_image

    # ================= Icon Drawing Vectors =================

    @staticmethod
    def _draw_logo(draw: ImageDraw.ImageDraw, w: int, h: int, fg: str):
        # Modern rounded squircle badge
        draw.rounded_rectangle([4, 4, w - 4, h - 4], radius=24, fill="#121622", outline=fg, width=4)
        # Inner dynamic electric bolt
        bolt = [
            (54, 14),
            (26, 50),
            (46, 50),
            (36, 82),
            (70, 44),
            (50, 44),
        ]
        draw.polygon(bolt, fill=fg)
        # Highlight reflection
        inner_bolt = [
            (52, 22),
            (34, 48),
            (48, 48),
            (42, 72),
            (62, 46),
            (48, 46),
        ]
        draw.polygon(inner_bolt, fill="#FFFFFF")

    @staticmethod
    def _draw_builder(draw: ImageDraw.ImageDraw, w: int, h: int, fg: str):
        # Modern Crossed Tools (Precision Studio Hammer & Wrench)
        # Wrench
        draw.line([(24, 72), (64, 32)], fill=fg, width=8)
        draw.arc([54, 18, 82, 46], start=45, end=315, fill=fg, width=8)
        # Screwdriver/Chisel
        draw.line([(72, 72), (32, 32)], fill=fg, width=8)
        draw.polygon([(24, 24), (36, 12), (44, 20), (32, 32)], fill=fg)

    @staticmethod
    def _draw_operations(draw: ImageDraw.ImageDraw, w: int, h: int, fg: str):
        # Modern Aerodynamic Rocket
        fuselage = [(48, 14), (66, 42), (60, 66), (36, 66), (30, 42)]
        draw.polygon(fuselage, fill=fg)
        # Porthole
        draw.ellipse([42, 32, 54, 44], fill="#121622")
        # Left & Right Wings
        draw.polygon([(30, 48), (18, 68), (34, 66)], fill=fg)
        draw.polygon([(66, 48), (78, 68), (62, 66)], fill=fg)
        # Thrust flame
        draw.polygon([(42, 70), (48, 84), (54, 70)], fill="#F43F5E")

    @staticmethod
    def _draw_ai(draw: ImageDraw.ImageDraw, w: int, h: int, fg: str):
        # Modern 4-point Sparkle Star (Gemini / Linear AI glyph)
        def sparkle(cx, cy, r):
            pts = []
            for i in range(8):
                ang = i * math.pi / 4
                rad = r if i % 2 == 0 else r * 0.28
                pts.append((cx + rad * math.cos(ang), cy + rad * math.sin(ang)))
            draw.polygon(pts, fill=fg)

        sparkle(42, 50, 32)
        sparkle(72, 24, 14)

    @staticmethod
    def _draw_open(draw: ImageDraw.ImageDraw, w: int, h: int, fg: str):
        # Modern Clean Folder
        draw.rounded_rectangle([16, 24, 44, 38], radius=4, fill=fg)
        draw.rounded_rectangle([14, 34, 82, 74], radius=6, outline=fg, width=6)
        draw.line([(20, 48), (76, 48)], fill=fg, width=5)

    @staticmethod
    def _draw_save(draw: ImageDraw.ImageDraw, w: int, h: int, fg: str):
        # Modern Floppy / Save Disk
        draw.rounded_rectangle([18, 18, 78, 78], radius=8, outline=fg, width=6)
        draw.rounded_rectangle([30, 18, 66, 40], radius=3, fill=fg)
        draw.rounded_rectangle([28, 52, 68, 74], radius=3, outline=fg, width=5)

    @staticmethod
    def _draw_export(draw: ImageDraw.ImageDraw, w: int, h: int, fg: str):
        # Modern Tray & Upload Arrow
        draw.line([(18, 48), (18, 76), (78, 76), (78, 48)], fill=fg, width=6)
        # Up Arrow
        draw.line([(48, 22), (48, 60)], fill=fg, width=6)
        draw.line([(32, 38), (48, 22), (64, 38)], fill=fg, width=6)

    @staticmethod
    def _draw_updates(draw: ImageDraw.ImageDraw, w: int, h: int, fg: str):
        # Smooth Refresh / Sync Loop
        draw.arc([18, 18, 78, 78], start=30, end=210, fill=fg, width=6)
        draw.polygon([(70, 46), (82, 54), (74, 34)], fill=fg)
        draw.arc([18, 18, 78, 78], start=210, end=390, fill=fg, width=6)
        draw.polygon([(26, 50), (14, 42), (22, 62)], fill=fg)

    @staticmethod
    def _draw_settings(draw: ImageDraw.ImageDraw, w: int, h: int, fg: str):
        # Modern Precision Gear
        draw.ellipse([26, 26, 70, 70], outline=fg, width=8)
        draw.ellipse([40, 40, 56, 56], fill=fg)
        for i in range(8):
            ang = i * math.pi / 4
            x1 = 48 + 32 * math.cos(ang)
            y1 = 48 + 32 * math.sin(ang)
            x2 = 48 + 44 * math.cos(ang)
            y2 = 48 + 44 * math.sin(ang)
            draw.line([(x1, y1), (x2, y2)], fill=fg, width=7)

    @staticmethod
    def _draw_about(draw: ImageDraw.ImageDraw, w: int, h: int, fg: str):
        # Modern Minimalist Info Circle
        draw.ellipse([16, 16, 80, 80], outline=fg, width=6)
        draw.ellipse([44, 28, 52, 36], fill=fg)
        draw.line([(48, 44), (48, 68)], fill=fg, width=6)
        draw.line([(42, 44), (48, 44)], fill=fg, width=5)
        draw.line([(42, 68), (54, 68)], fill=fg, width=5)

    @staticmethod
    def _draw_record(draw: ImageDraw.ImageDraw, w: int, h: int, fg: str):
        # Crisp solid circular recording beacon
        draw.ellipse([22, 22, 74, 74], fill=fg)

    @staticmethod
    def _draw_play(draw: ImageDraw.ImageDraw, w: int, h: int, fg: str):
        # Crisp right-pointing play triangle
        draw.polygon([(30, 22), (30, 74), (74, 48)], fill=fg)

    @staticmethod
    def _draw_pause(draw: ImageDraw.ImageDraw, w: int, h: int, fg: str):
        # Sleek double pause columns
        draw.rectangle([28, 22, 42, 74], fill=fg)
        draw.rectangle([54, 22, 68, 74], fill=fg)

    @staticmethod
    def _draw_stop(draw: ImageDraw.ImageDraw, w: int, h: int, fg: str):
        # Crisp solid stop square
        draw.rectangle([26, 26, 70, 70], fill=fg)

    @staticmethod
    def _draw_snip(draw: ImageDraw.ImageDraw, w: int, h: int, fg: str):
        # Crosshair / Viewfinder Anchor
        draw.line([(20, 34), (20, 20), (34, 20)], fill=fg, width=6)
        draw.line([(62, 20), (76, 20), (76, 34)], fill=fg, width=6)
        draw.line([(20, 62), (20, 76), (34, 76)], fill=fg, width=6)
        draw.line([(62, 76), (76, 76), (76, 62)], fill=fg, width=6)
        draw.ellipse([36, 36, 60, 60], outline=fg, width=6)

    @staticmethod
    def _draw_add(draw: ImageDraw.ImageDraw, w: int, h: int, fg: str):
        # Modern Plus Symbol
        draw.line([(48, 22), (48, 74)], fill=fg, width=7)
        draw.line([(22, 48), (74, 48)], fill=fg, width=7)

    @staticmethod
    def _draw_edit(draw: ImageDraw.ImageDraw, w: int, h: int, fg: str):
        # Precision Pen / Edit Angle
        draw.line([(24, 72), (38, 72)], fill=fg, width=6)
        draw.line([(24, 72), (24, 58)], fill=fg, width=6)
        draw.line([(26, 60), (62, 24), (72, 34), (36, 70)], fill=fg, width=6)

    @staticmethod
    def _draw_duplicate(draw: ImageDraw.ImageDraw, w: int, h: int, fg: str):
        # Layered Sheets / Copy Cards
        draw.rectangle([22, 34, 58, 74], outline=fg, width=5)
        draw.line([(34, 34), (34, 22), (74, 22), (74, 62), (58, 62)], fill=fg, width=5)

    @staticmethod
    def _draw_toggle(draw: ImageDraw.ImageDraw, w: int, h: int, fg: str):
        # Sleek Eye Vision Icon
        draw.arc([16, 26, 80, 70], start=20, end=160, fill=fg, width=6)
        draw.arc([16, 26, 80, 70], start=200, end=340, fill=fg, width=6)
        draw.ellipse([38, 38, 58, 58], fill=fg)

    @staticmethod
    def _draw_delete(draw: ImageDraw.ImageDraw, w: int, h: int, fg: str):
        # Modern Minimalist Trash Can
        draw.line([(24, 30), (72, 30)], fill=fg, width=6)
        draw.line([(40, 22), (56, 22)], fill=fg, width=5)
        draw.line([(30, 32), (34, 74), (62, 74), (66, 32)], fill=fg, width=6)
        draw.line([(42, 40), (42, 66)], fill=fg, width=4)
        draw.line([(54, 40), (54, 66)], fill=fg, width=4)

    @staticmethod
    def _draw_clear(draw: ImageDraw.ImageDraw, w: int, h: int, fg: str):
        # Crisp X Sweep
        draw.line([(26, 26), (70, 70)], fill=fg, width=6)
        draw.line([(70, 26), (26, 70)], fill=fg, width=6)

    @staticmethod
    def _draw_up(draw: ImageDraw.ImageDraw, w: int, h: int, fg: str):
        # Arrow Up
        draw.line([(48, 22), (48, 74)], fill=fg, width=6)
        draw.line([(28, 42), (48, 22), (68, 42)], fill=fg, width=6)

    @staticmethod
    def _draw_down(draw: ImageDraw.ImageDraw, w: int, h: int, fg: str):
        # Arrow Down
        draw.line([(48, 22), (48, 74)], fill=fg, width=6)
        draw.line([(28, 54), (48, 74), (68, 54)], fill=fg, width=6)

    @staticmethod
    def _draw_more(draw: ImageDraw.ImageDraw, w: int, h: int, fg: str):
        # 3 horizontal dots
        draw.ellipse([18, 40, 32, 54], fill=fg)
        draw.ellipse([41, 40, 55, 54], fill=fg)
        draw.ellipse([64, 40, 78, 54], fill=fg)

    @staticmethod
    def _draw_link(draw: ImageDraw.ImageDraw, w: int, h: int, fg: str):
        # Globe / Web URL icon
        draw.ellipse([16, 16, 80, 80], outline=fg, width=6)
        draw.ellipse([34, 16, 62, 80], outline=fg, width=5)
        draw.line([(16, 48), (80, 48)], fill=fg, width=5)

    @staticmethod
    def _draw_logs(draw: ImageDraw.ImageDraw, w: int, h: int, fg: str):
        # Terminal / Activity Log lines icon
        draw.rectangle([16, 20, 80, 76], outline=fg, width=5)
        draw.line([(26, 36), (70, 36)], fill=fg, width=5)
        draw.line([(26, 48), (70, 48)], fill=fg, width=5)
        draw.line([(26, 60), (54, 60)], fill=fg, width=5)

    @staticmethod
    def _draw_bolt(draw: ImageDraw.ImageDraw, w: int, h: int, fg: str):
        # Lightning bolt for Fast Fill
        pts = [(54, 14), (24, 52), (46, 52), (42, 82), (72, 44), (50, 44)]
        draw.polygon(pts, fill=fg)

    @staticmethod
    def _draw_shield(draw: ImageDraw.ImageDraw, w: int, h: int, fg: str):
        # Shield for Anti-Detect
        pts = [(48, 14), (78, 26), (74, 56), (48, 82), (22, 56), (18, 26)]
        draw.polygon(pts, outline=fg, width=6)
        draw.line([(36, 48), (45, 58), (62, 38)], fill=fg, width=6)

    @staticmethod
    def _draw_table(draw: ImageDraw.ImageDraw, w: int, h: int, fg: str):
        # Spreadsheet / CSV table icon
        draw.rectangle([16, 20, 80, 76], outline=fg, width=5)
        draw.line([(16, 38), (80, 38)], fill=fg, width=5)
        draw.line([(40, 38), (40, 76)], fill=fg, width=5)

    @staticmethod
    def _draw_sun(draw: ImageDraw.ImageDraw, w: int, h: int, fg: str):
        # Sun icon for Light Theme
        draw.ellipse([32, 32, 64, 64], outline=fg, width=6)
        for angle in range(0, 360, 45):
            rad = math.radians(angle)
            x1 = 48 + int(24 * math.cos(rad))
            y1 = 48 + int(24 * math.sin(rad))
            x2 = 48 + int(34 * math.cos(rad))
            y2 = 48 + int(34 * math.sin(rad))
            draw.line([(x1, y1), (x2, y2)], fill=fg, width=5)

    @staticmethod
    def _draw_moon(draw: ImageDraw.ImageDraw, w: int, h: int, fg: str):
        # Crescent moon icon for Dark Theme
        draw.ellipse([20, 20, 76, 76], outline=fg, width=6)
        draw.ellipse([38, 16, 82, 60], fill=(0, 0, 0, 0))
        draw.arc([20, 20, 76, 76], start=40, end=300, fill=fg, width=6)

    @staticmethod
    def _draw_fallback(draw: ImageDraw.ImageDraw, w: int, h: int, fg: str):
        draw.ellipse([24, 24, w - 24, h - 24], outline=fg, width=6)

    _GENERATORS = {
        "logo": _draw_logo,
        "builder": _draw_builder,
        "operations": _draw_operations,
        "ai": _draw_ai,
        "open": _draw_open,
        "save": _draw_save,
        "export": _draw_export,
        "updates": _draw_updates,
        "settings": _draw_settings,
        "about": _draw_about,
        "record": _draw_record,
        "play": _draw_play,
        "pause": _draw_pause,
        "stop": _draw_stop,
        "snip": _draw_snip,
        "add": _draw_add,
        "edit": _draw_edit,
        "duplicate": _draw_duplicate,
        "toggle": _draw_toggle,
        "delete": _draw_delete,
        "clear": _draw_clear,
        "up": _draw_up,
        "down": _draw_down,
        "more": _draw_more,
        "link": _draw_link,
        "globe": _draw_link,
        "logs": _draw_logs,
        "bolt": _draw_bolt,
        "shield": _draw_shield,
        "table": _draw_table,
        "sun": _draw_sun,
        "moon": _draw_moon,
    }

