import unittest
import asyncio
from unittest.mock import MagicMock, patch
from shohoj_macro.core.cdp_spatial_bridge import CDPSpatialBridge, _safe_sync_playwright
from shohoj_macro.core.player import MacroPlayer
from shohoj_macro.core.events import MacroEvent, EventType, ErrorPolicy


class TestPlaywrightAsyncIOSafety(unittest.TestCase):
    def test_safe_sync_playwright_inside_running_asyncio_loop(self):
        """
        Verify that _safe_sync_playwright runs a callback successfully even when
        an asyncio event loop is currently active on the calling thread.
        """
        async def _run_test_in_loop():
            # Verify loop is running on current thread
            loop = asyncio.get_running_loop()
            self.assertIsNotNone(loop)

            def _playwright_sync_action():
                # In standard Playwright Sync API, if this were called directly
                # on the loop thread, it would fail with Error("It looks like you are using...")
                # Here we verify _safe_sync_playwright offloads to a thread with no running loop.
                try:
                    active_loop = asyncio.get_running_loop()
                except RuntimeError:
                    active_loop = None
                return active_loop

            # Run through _safe_sync_playwright
            result_loop = _safe_sync_playwright(_playwright_sync_action)
            # Must run on a thread with NO running loop
            self.assertIsNone(result_loop)

        asyncio.run(_run_test_in_loop())

    def test_cdp_spatial_bridge_session_reuse(self):
        """
        Verify that wait_for_idle, take_screenshot, evaluate_js, and navigate
        reuse the existing session page when _session_active is True.
        """
        bridge = CDPSpatialBridge()
        bridge.ws_url = "ws://127.0.0.1:9222/devtools/browser/fake"
        bridge._session_active = True

        mock_page = MagicMock()
        mock_page.is_closed.return_value = False
        mock_page.screenshot.return_value = b"\xff\xd8\xff\xe0fake_jpeg"
        mock_page.evaluate.return_value = 42
        bridge._session_page = mock_page

        # 1. wait_for_idle should call page.wait_for_load_state directly without sync_playwright()
        bridge.wait_for_idle(timeout_ms=1000)
        mock_page.wait_for_load_state.assert_called_with("networkidle", timeout=1000)

        # 2. take_screenshot should call page.screenshot directly
        data = bridge.take_screenshot(quality=75)
        self.assertEqual(data, b"\xff\xd8\xff\xe0fake_jpeg")
        mock_page.screenshot.assert_called_with(type="jpeg", quality=75)

        # 3. evaluate_js should evaluate directly on session page
        val = bridge.evaluate_js("1 + 1")
        self.assertEqual(val, 42)
        mock_page.evaluate.assert_called_with("1 + 1")

        # 4. navigate should navigate session page directly
        mock_page.url = "http://example.com/other"
        bridge.navigate("http://example.com/target")
        mock_page.goto.assert_called_with("http://example.com/target", wait_until="domcontentloaded", timeout=25000)

    def test_player_self_heal_uses_take_screenshot_and_handles_errors(self):
        """
        Verify that MacroPlayer._self_heal uses bridge.take_screenshot and
        never raises unhandled exceptions.
        """
        player = MacroPlayer()
        player.cdp_bridge = MagicMock()
        player.cdp_bridge._connected = True
        player.cdp_bridge.get_element_rect.return_value = None
        player.cdp_bridge.take_screenshot.return_value = b"fake_screenshot"

        event = MacroEvent(
            event_type=EventType.CDP_PHYSICAL_INPUT,
            selector="#missing-input",
            text="hello"
        )

        logs = []
        player.on_log_message = lambda msg, level: logs.append((msg, level))

        # Should attempt self-heal, capture screenshot, pause, and return False without throwing
        healed = player._self_heal(event, row_idx=0)
        self.assertFalse(healed)
        player.cdp_bridge.wait_for_idle.assert_called_once()
        player.cdp_bridge.take_screenshot.assert_called_once_with(quality=60)
        self.assertTrue(any("Taking viewport screenshot" in m[0] for m in logs))

    def test_player_self_heal_exception_safety(self):
        """
        Verify that even if cdp_bridge methods throw arbitrary exceptions,
        _self_heal catches them and returns False cleanly instead of crashing playback.
        """
        player = MacroPlayer()
        player.cdp_bridge = MagicMock()
        player.cdp_bridge._connected = True
        player.cdp_bridge.get_element_rect.side_effect = RuntimeError("Simulated bridge failure")

        event = MacroEvent(
            event_type=EventType.CDP_PHYSICAL_INPUT,
            selector="#broken-input",
            text="test"
        )

        logs = []
        player.on_log_message = lambda msg, level: logs.append((msg, level))

        # Must not raise RuntimeError
        healed = player._self_heal(event, row_idx=0)
        self.assertFalse(healed)
        self.assertTrue(any("Idle Guardian self-heal warning" in m[0] for m in logs))


if __name__ == "__main__":
    unittest.main()
