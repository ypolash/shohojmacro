"""
Test Row 1 -> Row 2 Transition, Window Focus Safety & CDP Spatial Bridge Helpers
"""

import unittest
import threading
import time
from shohoj_macro.utils.win32_input import focus_window_robust, get_foreground_window_handle
from shohoj_macro.core.cdp_spatial_bridge import CDPSpatialBridge


class TestRowTransitionSafety(unittest.TestCase):

    def test_focus_window_robust_from_worker_thread(self):
        """Verify calling focus_window_robust from a background worker thread never deadlocks."""
        fg = get_foreground_window_handle()
        result_holder = []

        def worker():
            try:
                res = focus_window_robust(fg)
                result_holder.append(res)
            except Exception as e:
                result_holder.append(e)

        th = threading.Thread(target=worker, daemon=True)
        th.start()
        th.join(timeout=3.0)

        self.assertFalse(th.is_alive(), "focus_window_robust timed out/deadlocked on secondary worker thread!")
        self.assertTrue(len(result_holder) > 0)
        self.assertNotIsInstance(result_holder[0], Exception)

    def test_cdp_spatial_bridge_helper_methods_exist_and_safe(self):
        """Verify bring_to_front, get_element_rect, get_window_position exist and return safe fallbacks."""
        bridge = CDPSpatialBridge()
        # Not connected - should safely return defaults without AttributeError or crash
        self.assertIsNone(bridge.get_element_rect("#test"))
        self.assertEqual(bridge.get_window_position(), (0, 0))

        # bring_to_front when not connected should cleanly no-op
        try:
            bridge.bring_to_front()
        except Exception as e:
            self.fail(f"bring_to_front raised exception when disconnected: {e}")


if __name__ == "__main__":
    unittest.main()
