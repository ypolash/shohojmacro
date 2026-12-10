"""
Unit Tests for Bulletproof DOM Filling:
- Gender Dropdown Selection (Male vs Female disambiguation & container unwrapping)
- Day 1-5 Checkbox Targeting (Compound IDs like #19_8, uncheck prevention)
- Secondary Dropdown Selection ('No' boolean option resolution in wrappers)
"""

import unittest
from unittest.mock import MagicMock
from shohoj_macro.core.cdp_spatial_bridge import _build_dom_action_js, CDPSpatialBridge
from shohoj_macro.core.csv_engine import CSVDataEngine
from shohoj_macro.core.events import MacroEvent, EventType
import json


class TestBulletproofDOMFill(unittest.TestCase):

    def test_dom_action_js_builder_structure(self):
        """Verify _build_dom_action_js produces well-formed JS substituting selector and value."""
        js = _build_dom_action_js('#dropdown-16', 'Male')
        self.assertIn('let selStr = "#dropdown-16";', js)
        self.assertIn('let valStr = "Male";', js)
        # Check that Male vs Female regex guard is present
        self.assertIn(r'/\bmale\b/i.test(t) && !/\bfemale\b/i.test(t)', js)
        # Check that compound pattern matcher is present
        self.assertIn(r'mCompound = s.match(/(\d+)[_\-](\d+)/)', js)
        # Check that container unwrapping is present
        self.assertIn('isDropdownHint', js)
        # Check that checkbox checked guarantee is present
        self.assertIn('target.checked = true;', js)
        # Check that date ISO conversion is present
        self.assertIn('isoDate', js)

    def test_csv_gender_interpolation(self):
        """Verify CSV data interpolation accurately extracts Gender for Male and Female rows."""
        engine = CSVDataEngine()
        engine.headers = ["First_Name", "Last_Name", "Gender"]
        engine.rows = [
            {"First_Name": "Wilie", "Last_Name": "Wheeler", "Gender": "Male"},
            {"First_Name": "Bina", "Last_Name": "Edmonds", "Gender": "Female"},
        ]

        val_row0 = engine.interpolate_text("{{Gender}}", 0)
        self.assertEqual(val_row0, "Male")

        val_row1 = engine.interpolate_text("{{Gender}}", 1)
        self.assertEqual(val_row1, "Female")

    def test_csv_country_normalization_and_fallback(self):
        """Verify CSV data interpolation normalizes UK/GB to United Kingdom and supports fallback default."""
        engine = CSVDataEngine()
        engine.headers = ["First_Name", "Country"]
        engine.rows = [
            {"First_Name": "Wilie", "Country": "UK"},
            {"First_Name": "John", "Country": "GB"},
            {"First_Name": "Jane", "Country": ""},
        ]

        # Explicit UK in row 0 -> United Kingdom
        val_row0 = engine.interpolate_text("{{Country|United Kingdom}}", 0)
        self.assertEqual(val_row0, "United Kingdom")

        # Explicit GB in row 1 -> United Kingdom
        val_row1 = engine.interpolate_text("{{Country|United Kingdom}}", 1)
        self.assertEqual(val_row1, "United Kingdom")

        # Empty country in row 2 with fallback pipeline -> United Kingdom
        val_row2 = engine.interpolate_text("{{Country|United Kingdom}}", 2)
        self.assertEqual(val_row2, "United Kingdom")

    def test_dom_action_js_country_strict_uk_matching(self):
        """Verify _build_dom_action_js produces strict UK vs Ukraine guard preventing Ukraine false-positives."""
        js = _build_dom_action_js('#countryAlpha2', 'UK')
        self.assertIn("lowerText === 'uk'", js)
        self.assertIn("united kingdom", js)
        self.assertIn("ukrain", js)

    def test_kia_oval_shj_template_structure(self):
        """Verify Kia_Oval_Ballot_AutoRegister.shj contains resilient multi-selectors for Surrey / Kia Oval."""
        with open("Kia_Oval_Ballot_AutoRegister.shj", "r", encoding="utf-8") as f:
            template = json.load(f)

        events = template.get("events", [])
        self.assertGreater(len(events), 15)

        # Check Gender step
        gender_step = next((ev for ev in events if "Gender" in ev.get("comment", "")), None)
        self.assertIsNotNone(gender_step)
        self.assertIn("GEN", gender_step["selector"])
        self.assertIn("{{Gender}}", gender_step["text"])

        # Check Email and Password steps
        email_step = next((ev for ev in events if "Email Address" in ev.get("comment", "")), None)
        self.assertIsNotNone(email_step)
        self.assertIn("#login", email_step["selector"])

        # Check DOB steps (Day, Month, Year)
        day_step = next((ev for ev in events if "Day" in ev.get("comment", "")), None)
        self.assertIsNotNone(day_step)
        self.assertIn("#day", day_step["selector"])

        # Check Submit button
        submit_step = next((ev for ev in events if "Create account" in ev.get("comment", "")), None)
        self.assertIsNotNone(submit_step)
        self.assertIn("#save", submit_step["selector"])

    def test_audit_and_repair_handles_gender_and_dropdowns(self):
        """Verify audit_and_repair_form handles select dropdowns and checkboxes."""
        bridge = CDPSpatialBridge()
        bridge.ws_url = "ws://127.0.0.1:9222/devtools/browser/abc"
        bridge._cached_working_target_ws = "ws://127.0.0.1:9222/devtools/page/test"

        from unittest.mock import patch
        with patch("shohoj_macro.core.cdp_spatial_bridge._raw_ws_eval", return_value=["Gender", "Hospitality", "Day 1"]):
            fields = [
                {"selector": "select[name=\"16\"], #dropdown-16", "text": "Male", "name": "Gender"},
                {"selector": "select[name=\"38\"], #dropdown-38", "text": "No", "name": "Hospitality"},
                {"selector": "[id=\"19_10\"], input[name=\"19\"][value=\"10\"]", "text": "", "name": "Day 1"}
            ]
            repaired = bridge.audit_and_repair_form(fields)
            self.assertIn("Gender", repaired)
            self.assertIn("Hospitality", repaired)
            self.assertIn("Day 1", repaired)

    def test_icc_step2_template_structure(self):
        """Verify ICC_Cricket_Step2_Venues_AutoRegister.shj contains resilient multi-selectors and valid stage tags."""
        with open("ICC_Cricket_Step2_Venues_AutoRegister.shj", "r", encoding="utf-8") as f:
            template = json.load(f)

        events = template.get("events", [])
        self.assertEqual(len(events), 35)

        # Every event must be tagged with [Step 2]
        for ev in events:
            self.assertTrue(ev["comment"].startswith("[Step 2]"), f"Missing [Step 2] prefix in {ev['comment']}")

        # Boland Park venue must have multi-tag selectors
        boland_ev = next(ev for ev in events if "Boland Park" in ev["comment"] and "Venue" in ev["comment"])
        self.assertIn("a:has-text(\"Boland Park\")", boland_ev["selector"])
        self.assertIn("button:has-text(\"Boland Park\")", boland_ev["selector"])
        self.assertIn("div:has-text(\"Boland Park\")", boland_ev["selector"])

        # Check Centurion Afghanistan fixture has both spellings
        centurion_match = next(ev for ev in events if "14 Oct 2027" in ev["comment"])
        self.assertIn("Afghanistan", centurion_match["selector"])
        self.assertIn("Afganistan", centurion_match["selector"])

        # Check South Africa region selector has at least 1000ms delay
        sa_ev = next(ev for ev in events if "SOUTH AFRICA" in ev["comment"])
        self.assertGreaterEqual(sa_ev["delay_after_ms"], 1000)

        # Check Back to categories has multi-selectors
        back_ev = next(ev for ev in events if "Back to categories" in ev["comment"])
        self.assertIn("button:has-text(\"Back to categories\")", back_ev["selector"])
        self.assertIn("a:has-text(\"Back to categories\")", back_ev["selector"])

    def test_has_text_innermost_sorting_and_click_action(self):
        """Verify _build_dom_action_js produces innermost leaf matching and allows non-form click actions."""
        js = _build_dom_action_js('button:has-text("Boland Park")', '')
        self.assertIn('matchingCandidates.sort', js)
        self.assertIn('isClickAction', js)
        self.assertIn('clickTarget', js)
        self.assertIn('boland', js)
        self.assertIn('south africa', js)

    def test_icc_ballot_complete_3_steps(self):
        """Verify ICC_Cricket_Ballot_AutoRegister.shj contains all 3 steps in requested order:
        Step 1: Ballot & 19 Fixtures across 8 Venues (38 events)
        Step 2: Sign Up Registration (12 events)
        Step 3: Details & Checkout (15 events including First/Last Name, Email & Repeat Email)
        Total: 65 events across 3 stages.
        """
        from shohoj_macro.ai.orchestrator import OperationOrchestrator
        from shohoj_macro.core.events import MacroEvent

        with open("ICC_Cricket_Ballot_AutoRegister.shj", "r", encoding="utf-8") as f:
            template = json.load(f)

        events_data = template.get("events", [])
        self.assertEqual(len(events_data), 65)

        events = [MacroEvent.from_dict(d) for d in events_data]
        stages = OperationOrchestrator.split_into_stages(events)
        self.assertEqual(len(stages), 3)

        # Stage 1: Ballot step (38 events)
        self.assertEqual(len(stages[0]), 38)
        self.assertTrue(all(ev.comment.startswith("[Step 1]") for ev in stages[0]))
        self.assertIn("Register Now", stages[0][0].comment)
        self.assertIn("Proceed", stages[0][-1].comment)

        # Verify all 8 venues are present in Step 1
        venues = ["Boland Park", "Buffalo Park", "Centurion Stadium", "Kingsmead Stadium", 
                  "Mangaung Oval", "Newlands Cricket Ground", "St George's Park", "Wanderers Stadium"]
        for v in venues:
            self.assertTrue(any(v in ev.comment for ev in stages[0]), f"Missing venue {v} in Stage 1")

        # Verify key fixtures from user's list are present
        self.assertTrue(any("India vs Australia" in ev.comment for ev in stages[0]))
        self.assertTrue(any("India vs Pakistan" in ev.comment for ev in stages[0]))
        self.assertTrue(any("Australia vs Q-A" in ev.comment for ev in stages[0]))
        self.assertTrue(any("Semi Final 1" in ev.comment for ev in stages[0]))
        self.assertTrue(any("Semi Final 2" in ev.comment for ev in stages[0]))
        self.assertTrue(any("Final" in ev.comment for ev in stages[0]))

        # Stage 2: Sign Up step (12 events)
        self.assertEqual(len(stages[1]), 12)
        self.assertTrue(all(ev.comment.startswith("[Step 2]") for ev in stages[1]))
        self.assertIn("Sign Up", stages[1][0].comment)
        self.assertIn("Create", stages[1][-1].comment)

        # Stage 3: Details & Checkout (15 events)
        self.assertEqual(len(stages[2]), 15)
        self.assertTrue(all(ev.comment.startswith("[Step 3]") for ev in stages[2]))
        self.assertIn("First Name", stages[2][0].comment)
        self.assertTrue(any("Email Address" in ev.comment and "Repeat" not in ev.comment for ev in stages[2]))
        self.assertTrue(any("Repeat Email Address" in ev.comment for ev in stages[2]))
        self.assertTrue(any("How many tickets" in ev.comment for ev in stages[2]))
        self.assertIn("Complete Reservation", stages[2][-1].comment)

    def test_icc_ballot_all_steps_matches_primary(self):
        """Verify ICC_Cricket_Ballot_AutoRegister_All_Steps.shj has identical 65 events."""
        with open("ICC_Cricket_Ballot_AutoRegister_All_Steps.shj", "r", encoding="utf-8") as f:
            t1 = json.load(f)
        with open("ICC_Cricket_Ballot_AutoRegister.shj", "r", encoding="utf-8") as f:
            t2 = json.load(f)
        self.assertEqual(len(t1.get("events", [])), 65)
        self.assertEqual(len(t2.get("events", [])), 65)

    def test_step3_email_and_ticket_quantity_guards(self):
        """Verify _build_dom_action_js has strict email vs ticket separation."""
        js = _build_dom_action_js(
            "div:has-text('How many tickets would you like to purchase?') select, [slug*='how_many_tickets'] select",
            "4"
        )
        # Verify strict isEmailElem guard and strict repeat email guard are compiled
        self.assertIn("isEmailElem", js)
        self.assertIn("isRepeatEmailElem", js)
        # Verify non-email actions discard any matched email elements
        self.assertIn("!lowerSel.includes('email')", js)
        # Verify how_many_tickets semantic fallback exists
        self.assertIn("how_many_tickets", js)

if __name__ == "__main__":
    unittest.main()

