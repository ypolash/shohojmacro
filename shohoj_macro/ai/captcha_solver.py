from playwright.sync_api import sync_playwright
import json
import time
import random
from typing import List
from shohoj_macro.ai.openrouter_client import OpenRouterClient
from shohoj_macro.core.cdp_spatial_bridge import CDPSpatialBridge
from shohoj_macro.core.humanizer import HumanizerEngine
from shohoj_macro.utils.win32_input import send_mouse_click
from shohoj_macro.core.stealth_core import StealthCore
from shohoj_macro.core.settings_manager import SettingsManager

class ReCaptchaSolver:
    """Solves reCAPTCHA v2 image grid challenges using CDP and OpenRouter."""
    
    def __init__(self, cdp_bridge: CDPSpatialBridge, ai_client: OpenRouterClient):
        self.cdp = cdp_bridge
        self.ai = ai_client
        self.humanizer_enabled = True
        self.settings = SettingsManager()
        
    def _solve_on_page(self, page, rounds_to_run: int) -> bool:
        """Solves reCAPTCHA against an existing Playwright Page."""
        for round_idx in range(rounds_to_run):
            time.sleep(2) # Wait for images to load
            
            # 1. Check if challenge is solved or still visible
            challenge_frame = page.frame_locator("iframe[title*='recaptcha challenge']")
            
            if challenge_frame.count() == 0:
                print("[CaptchaSolver] Challenge frame gone. Solved!")
                return True
                
            # 2. Extract Instruction Text
            instruction_element = challenge_frame.locator(".rc-imageselect-instructions").first
            instruction_text = ""
            if instruction_element.count() > 0:
                instruction_text = instruction_element.inner_text()
            print(f"[CaptchaSolver] Round {round_idx + 1}: Instruction -> {instruction_text}")
            
            # 3. Capture the 3x3 or 4x4 image grid
            table_element = challenge_frame.locator(".rc-imageselect-table-33").first
            is_3x3 = True
            if table_element.count() == 0:
                table_element = challenge_frame.locator(".rc-imageselect-table-44").first
                is_3x3 = False
                
            if table_element.count() == 0:
                print("[CaptchaSolver] Could not locate image table.")
                time.sleep(1)
                continue
                
            # Take screenshot of the challenge grid table
            image_bytes = table_element.screenshot()
            
            # 4. Ask AI for which tiles to click
            system_prompt = self.settings.get(
                "captcha", 
                "custom_prompt", 
                "You are an automated vision assistant helping to solve an accessibility test."
            )
            
            grid_type = "3x3" if is_3x3 else "4x4"
            user_prompt = f"Instruction: {instruction_text}. Looking at this {grid_type} grid (indices 1 to {9 if is_3x3 else 16}), which tiles match the instruction? Return ONLY a JSON list of tile indices to click, e.g. [1, 5, 9]."
            
            ai_response = self.ai.ask_vision_json(system_prompt, user_prompt, image_bytes)
            print(f"[CaptchaSolver] AI suggested clicks: {ai_response}")
            
            if not ai_response:
                print("[CaptchaSolver] Empty or invalid response from Vision AI.")
                time.sleep(1)
                continue
                
            tiles_to_click: List[int] = []
            if isinstance(ai_response, list):
                tiles_to_click = ai_response
            elif isinstance(ai_response, dict):
                # Try common keys
                tiles_to_click = ai_response.get("tiles") or ai_response.get("indices") or []
                
            # 5. Physically Click the tiles using CDPSpatialBridge + Win32 Mouse
            if tiles_to_click:
                tiles = challenge_frame.locator("td.rc-imageselect-tile")
                total_tiles = tiles.count()
                
                for idx in tiles_to_click:
                    # Convert 1-based index to 0-based
                    tile_idx = idx - 1
                    if 0 <= tile_idx < total_tiles:
                        tile = tiles.nth(tile_idx)
                        box = tile.bounding_box()
                        if box:
                            # Account for window offset
                            offset_x, offset_y = self.cdp.get_window_position()
                            target_x = int(box['x'] + offset_x + (box['width'] / 2))
                            target_y = int(box['y'] + offset_y + (box['height'] / 2))
                            
                            # Humanized movement and click
                            if self.humanizer_enabled:
                                HumanizerEngine.move_humanized(
                                    target_x, target_y, duration_ms=130.0, curve_type="windmouse"
                                )
                            
                            hold_ms = StealthCore.calculate_human_click_hold_ms() if self.humanizer_enabled else 45.0
                            send_mouse_click("left", hold_ms=hold_ms)
                            time.sleep(random.uniform(0.3, 0.7))
                            
            # 6. Click Verify / Next
            verify_button = challenge_frame.locator("#recaptcha-verify-button").first
            if verify_button.count() > 0:
                box = verify_button.bounding_box()
                if box:
                    offset_x, offset_y = self.cdp.get_window_position()
                    target_x = int(box['x'] + offset_x + (box['width'] / 2))
                    target_y = int(box['y'] + offset_y + (box['height'] / 2))
                    
                    if self.humanizer_enabled:
                        HumanizerEngine.move_humanized(target_x, target_y, duration_ms=120.0, curve_type="windmouse")
                        
                    hold_ms = StealthCore.calculate_human_click_hold_ms() if self.humanizer_enabled else 45.0
                    send_mouse_click("left", hold_ms=hold_ms)
                    
        print("[CaptchaSolver] Failed to solve CAPTCHA within max rounds.")
        return False

    def solve(self, max_rounds: int = None) -> bool:
        """
        Solves the captcha loop.
        Assumes the checkbox was already clicked and the challenge iframe is visible.
        """
        if not self.cdp.is_alive() or not self.cdp.ws_url:
            print("[CaptchaSolver] CDP connection not active.")
            return False
            
        rounds_to_run = max_rounds or self.settings.get("captcha", "max_retry_rounds", 4)
        print(f"[CaptchaSolver] Starting CAPTCHA solve loop. Max rounds: {rounds_to_run}")

        # If cdp has an active session page, reuse it directly!
        if getattr(self.cdp, '_session_active', False):
            page = getattr(self.cdp, 'get_session_page', lambda: None)()
            if page:
                try:
                    return self._solve_on_page(page, rounds_to_run)
                except Exception as e:
                    print(f"[CaptchaSolver] Session solve error: {e}")
                    return False

        # Standalone connection via safe runner
        def _standalone():
            with sync_playwright() as p:
                try:
                    browser = p.chromium.connect_over_cdp(self.cdp.ws_url)
                except Exception as e:
                    print(f"[CaptchaSolver] CDP Connection error: {e}")
                    return False
                    
                try:
                    context = browser.contexts[0] if browser.contexts else browser.new_context()
                    valid_pages = [page for page in context.pages if not page.url.startswith("chrome-extension://")]
                    if not valid_pages:
                        print("[CaptchaSolver] No valid page found.")
                        return False
                    page = valid_pages[-1]
                    return self._solve_on_page(page, rounds_to_run)
                finally:
                    browser.close()

        from shohoj_macro.core.cdp_spatial_bridge import _safe_sync_playwright
        try:
            return _safe_sync_playwright(_standalone)
        except Exception as e:
            print(f"[CaptchaSolver] Standalone solve error: {e}")
            return False
