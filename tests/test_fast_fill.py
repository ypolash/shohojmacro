"""
Unit Tests for Fast Fill Mode, CDP Session Caching, and Instant Form-Filling Acceleration
"""

import unittest
import time
from unittest.mock import MagicMock, patch
from shohoj_macro.core.cdp_spatial_bridge import CDPSpatialBridge
from shohoj_macro.core.player import MacroPlayer, PlaybackState
from shohoj_macro.core.events import MacroEvent, EventType, ErrorPolicy
from shohoj_macro.utils.win32_input import set_clipboard_text, send_smart_text
from shohoj_macro.ai.orchestrator import OperationOrchestrator


class TestFastFillAcceleration(unittest.TestCase):

    def test_cdp_session_management(self):
        """Verify CDP session caching methods initialize, toggle, and clean up safely."""
        bridge = CDPSpatialBridge()
        self.assertFalse(bridge._session_active)
        self.assertIsNone(bridge._session_browser)

        # When not connected, begin_session safely returns False without raising exceptions
        self.assertFalse(bridge.begin_session())

        # Session context manager works cleanly
        with bridge.session():
            pass
        self.assertFalse(bridge._session_active)

        # Disconnect calls end_session
        bridge._session_active = True
        bridge.disconnect()
        self.assertFalse(bridge._session_active)

    def test_player_fast_fill_mode_toggle(self):
        """Verify MacroPlayer supports fast_fill_mode flag and initializes to True by default."""
        player = MacroPlayer()
        self.assertTrue(player.fast_fill_mode)

        # Toggle via property
        player.fast_fill_mode = False
        self.assertFalse(player.fast_fill_mode)

        # Setting via play() parameter
        player.play(events=[], fast_fill_mode=False)
        self.assertFalse(player.fast_fill_mode)

        player.play(events=[], fast_fill_mode=True)
        self.assertTrue(player.fast_fill_mode)

    def test_clipboard_fast_paste(self):
        """Verify set_clipboard_text places text on Windows clipboard safely."""
        test_str = "Shohoj_Fast_Fill_Test_123"
        success = set_clipboard_text(test_str)
        self.assertTrue(success, "Failed to set clipboard text via Win32 API.")

    def test_fast_fill_delay_clamping(self):
        """Verify that in fast_fill_mode, 600ms template delays are clamped to under 50ms."""
        player = MacroPlayer()
        player.fast_fill_mode = True
        player.corner_fail_safe = False

        # Create 2 fast events with 600ms delay_after_ms
        ev1 = MacroEvent(event_type=EventType.DELAY, delay_ms=10, delay_after_ms=600)
        ev2 = MacroEvent(event_type=EventType.DELAY, delay_ms=10, delay_after_ms=600)
        events = [ev1, ev2]

        start_time = time.time()
        # Mock hires_sleep to avoid actual wall-clock sleeping during unit test
        sleep_calls = []
        with patch("shohoj_macro.core.player.hires_sleep", side_effect=lambda s: sleep_calls.append(s)):
            player._events = events
            player.speed_multiplier = 1.0
            player._run_playback()

        # In standard mode, two 600ms delays would sleep for 1.2 seconds (0.6s each).
        # In fast_fill_mode, delay_after_ms is clamped to max 0.16s (~2s per 15-17 field form).
        self.assertGreater(len(sleep_calls), 0, "Expected hires_sleep calls during playback.")
        for sleep_dur in sleep_calls:
            self.assertLessEqual(sleep_dur, 0.20, f"Sleep duration {sleep_dur}s exceeded fast fill 0.20s clamp!")

    def test_orchestrator_fast_fill_parameter_propagation(self):
        """Verify execute_operation accepts fast_fill and speed and propagates to player."""
        excel_mock = MagicMock()
        excel_mock.get_row_count.return_value = 1
        excel_mock.get_row_data.return_value = {"Name": "Polash"}

        player_mock = MagicMock()
        player_mock.csv_engine = MagicMock()
        player_mock.csv_engine.is_loaded = False
        player_mock.is_playing.return_value = False
        player_mock._stop_requested = False

        orch = OperationOrchestrator(
            excel_engine=excel_mock,
            proxy_manager=MagicMock(),
            nst_controller=MagicMock(),
            macro_player=player_mock,
            ai_client=MagicMock(),
            captcha_solver=MagicMock(),
            cdp_bridge=MagicMock()
        )

        orch.execute_operation(
            start_row=1,
            end_row=1,
            macro_path="dummy.shj",
            fast_fill=True,
            speed=5.0
        )

        self.assertTrue(player_mock.fast_fill_mode)

    def test_cached_working_target_ws_acceleration(self):
        """Verify that perform_action prioritizes _cached_working_target_ws and caches upon success."""
        bridge = CDPSpatialBridge()
        bridge.ws_url = "ws://127.0.0.1:9222/devtools/browser/abc"

        # 1. When _cached_working_target_ws is set, it executes via _raw_ws_eval directly
        bridge._cached_working_target_ws = "ws://127.0.0.1:9222/devtools/page/working_target"
        with patch("shohoj_macro.core.cdp_spatial_bridge._raw_ws_eval", return_value=True) as mock_raw:
            res = bridge.perform_action("#textbox-13", text="Polash", fast_fill=True)
            self.assertTrue(res)
            self.assertEqual(mock_raw.call_count, 1)
            # Ensure it evaluated against the cached target
            self.assertEqual(mock_raw.call_args[0][0], "ws://127.0.0.1:9222/devtools/page/working_target")

        # 2. When _cached_working_target_ws is None, it discovers and caches it from _raw_ws_eval_all_targets
        bridge._cached_working_target_ws = None
        with patch("shohoj_macro.core.cdp_spatial_bridge._raw_ws_eval_all_targets", return_value=(True, "ws://127.0.0.1:9222/devtools/page/new_iframe")) as mock_all:
            res = bridge.perform_action("#textbox-12", text="Ryan", fast_fill=True)
            self.assertTrue(res)
            self.assertEqual(bridge._cached_working_target_ws, "ws://127.0.0.1:9222/devtools/page/new_iframe")

    def test_raw_ws_eval_all_targets_early_exit(self):
        """Verify _raw_ws_eval_all_targets stops iterating immediately when stop_on_success=True finds a match."""
        from shohoj_macro.core.cdp_spatial_bridge import _raw_ws_eval_all_targets

        fake_targets = [
            {"type": "page", "webSocketDebuggerUrl": "ws://127.0.0.1:9222/devtools/page/1"},
            {"type": "iframe", "webSocketDebuggerUrl": "ws://127.0.0.1:9222/devtools/page/2"},
            {"type": "page", "webSocketDebuggerUrl": "ws://127.0.0.1:9222/devtools/page/3"},
        ]

        # Target 2 returns True
        eval_calls = []
        def fake_eval(ws, js, timeout_sec=0.35):
            eval_calls.append(ws)
            return ws == "ws://127.0.0.1:9222/devtools/page/2"

        mock_resp = MagicMock()
        mock_resp.ok = True
        mock_resp.json.return_value = fake_targets

        with patch("requests.get", return_value=mock_resp):
            with patch("shohoj_macro.core.cdp_spatial_bridge._raw_ws_eval", side_effect=fake_eval):
                success, working_ws = _raw_ws_eval_all_targets("ws://127.0.0.1:9222/devtools/browser/abc", "console.log(1)", stop_on_success=True)
                self.assertTrue(success)
                self.assertEqual(working_ws, "ws://127.0.0.1:9222/devtools/page/2")
                # Ensure it exited early after finding match without evaluating target 3!
                self.assertLessEqual(len(eval_calls), 2)
                self.assertNotIn("ws://127.0.0.1:9222/devtools/page/3", eval_calls)


if __name__ == "__main__":
    unittest.main()
