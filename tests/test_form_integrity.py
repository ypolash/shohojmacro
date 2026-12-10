"""
Unit Tests for Form Integrity Guard, Smart Synonym Interpolation, and Form Readiness Probing
"""

import unittest
from unittest.mock import MagicMock, patch
from shohoj_macro.core.csv_engine import CSVDataEngine
from shohoj_macro.core.cdp_spatial_bridge import CDPSpatialBridge
from shohoj_macro.core.player import MacroPlayer
from shohoj_macro.core.events import MacroEvent, EventType


class TestFormIntegrity(unittest.TestCase):

    def test_csv_synonyms_and_name_splitting(self):
        """Verify CSVDataEngine intelligently matches field synonyms and splits full names."""
        engine = CSVDataEngine()
        engine.headers = ["Name", "Phone", "Email Address"]
        engine.rows = [
            {"Name": "Robertlee Tonneson", "Phone": "7769978867", "Email Address": "tonneson@outlook.com"}
        ]

        # 1. Full name splits into First_Name and Last_Name
        self.assertEqual(engine.interpolate_text("{{First_Name}}", 0), "Robertlee")
        self.assertEqual(engine.interpolate_text("{{Last_Name}}", 0), "Tonneson")

        # 2. Email Address matches {{Email}}
        self.assertEqual(engine.interpolate_text("{{Email}}", 0), "tonneson@outlook.com")

        # 3. Phone matches {{Mobile}} and auto-normalizes UK 10-digit to 11-digit with leading 0
        self.assertEqual(engine.interpolate_text("{{Mobile}}", 0), "07769978867")

    def test_uk_phone_normalization(self):
        """Verify UK mobile numbers are normalized with leading 0 if 10 digits starting with 7."""
        engine = CSVDataEngine()
        engine.headers = ["Mobile"]
        engine.rows = [
            {"Mobile": "7712345678"},  # 10 digits starting with 7
            {"Mobile": "07712345678"}, # 11 digits already starting with 0
            {"Mobile": "+447712345678"} # Already international
        ]

        self.assertEqual(engine.interpolate_text("{{Mobile}}", 0), "07712345678")
        self.assertEqual(engine.interpolate_text("{{Mobile}}", 1), "07712345678")
        self.assertEqual(engine.interpolate_text("{{Mobile}}", 2), "+447712345678")

    def test_cdp_audit_and_repair_form(self):
        """Verify CDPSpatialBridge.audit_and_repair_form identifies and repairs blank fields."""
        bridge = CDPSpatialBridge()
        bridge.ws_url = "ws://127.0.0.1:9222/devtools/browser/abc"
        bridge._cached_working_target_ws = "ws://127.0.0.1:9222/devtools/page/active"

        # Mock _raw_ws_eval returning a list of repaired field names
        with patch("shohoj_macro.core.cdp_spatial_bridge._raw_ws_eval", return_value=["First Name", "Mobile"]):
            fields = [
                {"selector": "#textbox-12", "text": "Robertlee", "name": "First Name"},
                {"selector": "#textbox-2", "text": "07769978867", "name": "Mobile"}
            ]
            repaired = bridge.audit_and_repair_form(fields)
            self.assertIn("First Name", repaired)
            self.assertIn("Mobile", repaired)

    def test_player_verify_and_repair_form(self):
        """Verify MacroPlayer.verify_and_repair_form invokes bridge audit and logs repair notices."""
        player = MacroPlayer()
        player.cdp_bridge = MagicMock()
        player.cdp_bridge._connected = True
        player.cdp_bridge.audit_and_repair_form.return_value = ["First Name"]

        ev1 = MacroEvent(event_type=EventType.CDP_PHYSICAL_INPUT, selector="#textbox-12", text="Robertlee", comment="First Name")
        ev2 = MacroEvent(event_type=EventType.CDP_PHYSICAL_INPUT, selector="#textbox-13", text="Tonneson", comment="Last Name")

        logs = []
        player.on_log_message = lambda msg, level: logs.append((msg, level))

        repaired = player.verify_and_repair_form([ev1, ev2], row_idx=0)
        self.assertEqual(repaired, ["First Name"])
        self.assertTrue(any("Form Integrity Guard auto-healed" in m[0] for m in logs))

    def test_readiness_probe(self):
        """Verify _wait_for_form_ready polls targets and caches working target upon discovery."""
        bridge = CDPSpatialBridge()
        bridge.ws_url = "ws://127.0.0.1:9222/devtools/browser/abc"

        with patch("shohoj_macro.core.cdp_spatial_bridge._raw_ws_eval_all_targets", return_value=(True, "ws://127.0.0.1:9222/devtools/page/new_iframe")):
            ready = bridge._wait_for_form_ready(timeout_sec=1.0)
            self.assertTrue(ready)
            self.assertEqual(bridge._cached_working_target_ws, "ws://127.0.0.1:9222/devtools/page/new_iframe")


if __name__ == "__main__":
    unittest.main()
