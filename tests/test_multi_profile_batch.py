import unittest
from unittest.mock import patch, MagicMock
from shohoj_macro.core.nst_controller import NSTController
from shohoj_macro.core.events import MacroEvent
from shohoj_macro.core.csv_engine import CSVDataEngine
from shohoj_macro.ai.orchestrator import OperationOrchestrator

class TestMultiProfileBatch(unittest.TestCase):

    def test_match_browsers_to_rows_email(self):
        nst = NSTController()
        batch_rows = [
            {"row": 500, "email": "alice@test.com", "profile": "500", "first_name": "Alice", "last_name": "Smith"},
            {"row": 501, "email": "bob@test.com", "profile": "501", "first_name": "Bob", "last_name": "Jones"},
        ]
        available_browsers = [
            {
                "port": 9223,
                "ws_url": "ws://127.0.0.1:9223/devtools/browser/bob",
                "identifiers": ["bob@test.com", "User Details"]
            },
            {
                "port": 9222,
                "ws_url": "ws://127.0.0.1:9222/devtools/browser/alice",
                "identifiers": ["alice@test.com", "User Details"]
            }
        ]

        matched = nst.match_browsers_to_rows(batch_rows, available_browsers)
        self.assertEqual(len(matched), 2)
        # Row 500 should match port 9222 (alice)
        self.assertEqual(matched[500]["port"], 9222)
        self.assertEqual(matched[500]["ws_url"], "ws://127.0.0.1:9222/devtools/browser/alice")
        # Row 501 should match port 9223 (bob)
        self.assertEqual(matched[501]["port"], 9223)
        self.assertEqual(matched[501]["ws_url"], "ws://127.0.0.1:9223/devtools/browser/bob")

    def test_match_browsers_to_rows_profile_name_or_row_number(self):
        nst = NSTController()
        batch_rows = [
            {"row": 500, "email": "user500@example.com", "profile": "Profile_500", "first_name": "P500", "last_name": "User"},
            {"row": 501, "email": "user501@example.com", "profile": "Profile_501", "first_name": "P501", "last_name": "User"},
            {"row": 502, "email": "user502@example.com", "profile": "Profile_502", "first_name": "P502", "last_name": "User"},
        ]
        available_browsers = [
            {
                "port": 9224,
                "ws_url": "ws://127.0.0.1:9224/devtools/browser/502",
                "identifiers": ["NSTBrowser - Profile_502", "502"]
            },
            {
                "port": 9222,
                "ws_url": "ws://127.0.0.1:9222/devtools/browser/500",
                "identifiers": ["Profile_500", "500"]
            },
            {
                "port": 9223,
                "ws_url": "ws://127.0.0.1:9223/devtools/browser/501",
                "identifiers": ["Profile_501", "501"]
            }
        ]

        matched = nst.match_browsers_to_rows(batch_rows, available_browsers)
        self.assertEqual(matched[500]["port"], 9222)
        self.assertEqual(matched[501]["port"], 9223)
        self.assertEqual(matched[502]["port"], 9224)

    def test_match_browsers_sequential_fallback(self):
        nst = NSTController()
        batch_rows = [
            {"row": 500, "email": "x1@test.com", "profile": "", "first_name": "X", "last_name": "One"},
            {"row": 501, "email": "x2@test.com", "profile": "", "first_name": "X", "last_name": "Two"},
        ]
        # Browser tabs have generic names with no matching text
        available_browsers = [
            {
                "port": 9222,
                "ws_url": "ws://127.0.0.1:9222/devtools/browser/1",
                "identifiers": ["New Tab", "Google"]
            },
            {
                "port": 9223,
                "ws_url": "ws://127.0.0.1:9223/devtools/browser/2",
                "identifiers": ["New Tab", "Google"]
            }
        ]

        matched = nst.match_browsers_to_rows(batch_rows, available_browsers)
        self.assertEqual(len(matched), 2)
        self.assertEqual(matched[500]["port"], 9222)
        self.assertEqual(matched[501]["port"], 9223)

    def test_get_all_running_browsers(self):
        nst = NSTController()

        mock_version_resp = MagicMock()
        mock_version_resp.ok = True
        mock_version_resp.status_code = 200
        mock_version_resp.json.return_value = {
            "webSocketDebuggerUrl": "ws://localhost:9222/devtools/browser/test-id",
            "Browser": "Chrome/120.0"
        }

        mock_json_resp = MagicMock()
        mock_json_resp.ok = True
        mock_json_resp.status_code = 200
        mock_json_resp.json.return_value = [
            {
                "type": "page",
                "title": "500 - User Details",
                "url": "https://accounts.icc-cricket.com/signup",
                "webSocketDebuggerUrl": "ws://localhost:9222/devtools/page/tab1"
            }
        ]

        def mock_get(url, *args, **kwargs):
            if "version" in url:
                return mock_version_resp
            return mock_json_resp

        mock_netstat = b"  TCP    127.0.0.1:9222         0.0.0.0:0              LISTENING       1234\r\n"
        with patch("subprocess.check_output", return_value=mock_netstat):
            with patch("requests.get", side_effect=mock_get):
                browsers = nst.get_all_running_browsers()
                self.assertEqual(len(browsers), 1)
                b = browsers[0]
                self.assertEqual(b["port"], 9222)
                self.assertEqual(b["ws_url"], "ws://localhost:9222/devtools/browser/test-id")
                self.assertTrue(any("500" in ident for ident in b["identifiers"]))

    def test_orchestrator_batch_loop_isolation(self):
        """Verify that multi-profile batch creates independent players with row-specific interpolated data."""
        mock_excel = MagicMock(spec=CSVDataEngine)
        mock_excel.get_row_data.side_effect = lambda idx: {
            "Email": f"user{idx + 1}@domain.com",
            "First Name": f"First{idx + 1}",
            "Last Name": f"Last{idx + 1}",
            "Status": "READY"
        }
        mock_excel.interpolate_text.side_effect = lambda t, idx: t.replace("{{Email}}", f"user{idx + 1}@domain.com")

        mock_nst = MagicMock()
        mock_nst.get_all_running_browsers.return_value = [
            {"port": 9222, "ws_url": "ws://127.0.0.1:9222", "identifiers": ["user500@domain.com"]},
            {"port": 9223, "ws_url": "ws://127.0.0.1:9223", "identifiers": ["user501@domain.com"]}
        ]
        mock_nst.match_browsers_to_rows.return_value = {
            500: {"port": 9222, "ws_url": "ws://127.0.0.1:9222"},
            501: {"port": 9223, "ws_url": "ws://127.0.0.1:9223"}
        }

        orch = OperationOrchestrator(
            excel_engine=mock_excel,
            proxy_manager=MagicMock(),
            nst_controller=mock_nst,
            macro_player=MagicMock(),
            ai_client=MagicMock(),
            captcha_solver=MagicMock(),
            cdp_bridge=MagicMock()
        )

        template_ev = [
            MacroEvent(event_type="cdp_type", text="{{Email}}", comment="[Step 1] Fill Email")
        ]

        states_notified = []
        orch.on_execution_state_change = lambda s, c, e: states_notified.append((s, c, e))

        # Run with semi_automated=False so it runs through and finishes
        with patch("shohoj_macro.ai.orchestrator.CDPSpatialBridge"):
            with patch("shohoj_macro.ai.orchestrator.MacroPlayer") as MockPlayer:
                mock_p = MagicMock()
                mock_p.is_playing.return_value = False
                mock_p._stop_requested = False
                mock_p.had_step_error = False
                MockPlayer.return_value = mock_p

                orch._run_batch_loop(
                    start_row=500,
                    end_row=501,
                    template_events=template_ev,
                    target_url="",
                    semi_automated=False,
                    is_csv=True,
                    profile_column="",
                    fast_fill=True,
                    speed=1.0,
                    concurrency=2
                )

        self.assertIn(("RUNNING", 500, 501), states_notified)
        self.assertIn(("FINISHED", 501, 501), states_notified)
        # Check that both rows were marked Complete
        orch.excel.mark_row_status.assert_any_call(499, "Status", "Complete")
        orch.excel.mark_row_status.assert_any_call(500, "Status", "Complete")

if __name__ == "__main__":
    unittest.main()
