"""
Unit Tests for Idle Guardian Self-Healing, Semantic Fallbacks, and State Machine Safety
"""

import unittest
from unittest.mock import MagicMock, patch
from shohoj_macro.core.player import MacroPlayer, PlaybackState
from shohoj_macro.core.events import MacroEvent, EventType, ErrorPolicy
from shohoj_macro.ai.orchestrator import OperationOrchestrator


class TestIdleGuardianStateSafety(unittest.TestCase):

    def test_retry_3_failure_marks_step_error(self):
        """Verify that when RETRY_3 attempts are exhausted, the step is recorded as a failure."""
        player = MacroPlayer()
        player.corner_fail_safe = False
        player.cdp_bridge = MagicMock()
        player.cdp_bridge._connected = False

        event = MacroEvent(
            event_type=EventType.CDP_PHYSICAL_INPUT,
            selector="#textbox-12",
            error_policy=ErrorPolicy.RETRY_3,
            comment="Type First Name"
        )
        player._events = [event]

        player._run_playback()

        self.assertTrue(player.had_step_error, "had_step_error should be True after RETRY_3 exhausts attempts")
        self.assertTrue(player._stop_requested, "_stop_requested should be True after RETRY_3 failure")
        self.assertEqual(player.last_error_step, 0)
        self.assertIn("failed", player.last_error_message)

    def test_self_heal_semantic_fallback(self):
        """Verify _self_heal tries numeric name fallback when exact ID is missing."""
        player = MacroPlayer()
        player.corner_fail_safe = False
        player.cdp_bridge = MagicMock()
        player.cdp_bridge._connected = True
        player.cdp_bridge.wait_for_idle.return_value = None
        player.cdp_bridge.get_element_rect.return_value = None

        event = MacroEvent(
            event_type=EventType.CDP_PHYSICAL_INPUT,
            selector="#textbox-12",
            error_policy=ErrorPolicy.RETRY_3,
            comment="Type First Name"
        )

        executed_selectors = []
        def mock_execute(ev, row):
            executed_selectors.append(ev.selector)
            if ev.selector == 'input[name="12"]':
                return # Success!
            raise Exception("not found")

        with patch.object(player, '_execute_single_event', side_effect=mock_execute):
            healed = player._self_heal(event, 0)
            self.assertTrue(healed, "Self-heal should succeed using input[name='12'] fallback!")
            self.assertEqual(event.selector, 'input[name="12"]')

    def test_orchestrator_suppresses_row_filled_on_paused_issue(self):
        """Verify orchestrator logs a warning and does NOT log 'Row filled!' when player pauses on issue."""
        excel_mock = MagicMock()
        excel_mock.get_row_count.return_value = 1
        excel_mock.get_row_data.return_value = {"First_Name": "Ryan"}

        player_mock = MagicMock()
        player_mock.csv_engine = MagicMock()
        player_mock.csv_engine.is_loaded = False
        player_mock.is_playing.return_value = False
        player_mock.is_paused.return_value = True
        player_mock.had_step_error = True
        player_mock.last_error_message = "Missing element '#textbox-12'"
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

        logged_messages = []
        orch.on_log = lambda msg: logged_messages.append(msg)

        # Directly run _run_loop logic for 1 row
        with patch.object(orch, '_manual_resume_event') as mock_event:
            # Set resume event immediately to avoid blocking in unit test
            mock_event.is_set.return_value = True
            with patch("shohoj_macro.ai.orchestrator.MacroStorage.load_macro_from_file", return_value=([], None)):
                orch._run_loop(
                    start_row=1,
                    end_row=1,
                    macro_path="dummy.shj",
                    target_url="",
                    semi_automated=True,
                    is_csv=False
                )

        # Check logs
        all_logs = " ".join(logged_messages)
        self.assertNotIn("Row 1 filled!", all_logs, "Orchestrator must NOT declare 'Row filled!' when player paused on step error!")
        self.assertIn("encountered a step issue", all_logs, "Orchestrator should log warning about step issue!")


if __name__ == "__main__":
    unittest.main()
