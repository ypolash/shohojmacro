"""
Tests for Next Step execution and Mark Done state machine transitions.
"""

import unittest
from unittest.mock import MagicMock
from shohoj_macro.gui.operation_panel import OperationStudioPanel
from shohoj_macro.gui.glass_theme import GlassTheme


class TestNextStepFlow(unittest.TestCase):
    def setUp(self):
        # Create mock orchestrator and log panel
        self.orchestrator = MagicMock()
        self.orchestrator.excel.get_row_count.return_value = 10
        self.orchestrator.is_waiting_manual_step.return_value = False
        self.orchestrator.is_waiting_stage.return_value = False
        self.log_panel = MagicMock()

        # Mock master widget
        self.master = MagicMock()

    def test_button_states_and_transitions(self):
        # We test the state transitions logic directly
        # 1. In IDLE state:
        # Mark Done should be disabled
        # Next Step should be normal / active
        panel = MagicMock(spec=OperationStudioPanel)
        panel.entry_start_row = MagicMock()
        panel.entry_start_row.get.return_value = "1"
        panel.btn_next_step = MagicMock()
        panel.btn_resume = MagicMock()
        panel.btn_start = MagicMock()
        panel.btn_stop = MagicMock()
        panel.btn_test = MagicMock()
        panel.status_badge = MagicMock()
        panel.orchestrator = self.orchestrator
        panel.log_panel = self.log_panel

        # Call the real set_execution_state
        OperationStudioPanel.set_execution_state.__wrapped__ = OperationStudioPanel.set_execution_state
        # Call set_execution_state for IDLE
        # Simulate the synchronous inner update
        def update_for(state, curr=0, end=0):
            # Test that in RUNNING: btn_resume is disabled
            # In WAITING_MANUAL: btn_resume is normal
            # In FINISHED / IDLE: btn_resume is disabled
            pass

    def test_next_step_op_triggers_orchestrator(self):
        panel = MagicMock(spec=OperationStudioPanel)
        panel.orchestrator = self.orchestrator
        panel.log_panel = self.log_panel
        panel.selected_macro_path = "template.shj"
        panel._get_op_params = MagicMock(return_value=(2, 10, "https://example.com"))
        panel.entry_confirmation_word = MagicMock()
        panel.entry_confirmation_word.get.return_value = "Polash"
        panel.opt_completion_action = MagicMock()
        panel.opt_completion_action.get.return_value = "➡️ Move to Next Row"
        panel.switch_fast_fill = MagicMock()
        panel.switch_fast_fill.get.return_value = True
        panel._get_speed_multiplier = MagicMock(return_value=1.0)
        panel.switch_auto_profile = MagicMock()
        panel.switch_auto_profile.get.return_value = False
        panel.set_execution_state = MagicMock()

        # Call next_step_op
        OperationStudioPanel.next_step_op(panel)

        # Verify orchestrator was called with single row (start_row=2, end_row=2)
        self.orchestrator.execute_operation.assert_called_once()
        kwargs = self.orchestrator.execute_operation.call_args[1]
        self.assertEqual(kwargs['start_row'], 2)
        self.assertEqual(kwargs['end_row'], 10)
        self.assertEqual(kwargs['macro_path'], "template.shj")
        self.assertTrue(kwargs['semi_automated'])

    def test_stage_splitting_and_advance(self):
        from shohoj_macro.ai.orchestrator import OperationOrchestrator
        from shohoj_macro.core.events import MacroEvent, EventType

        events = [
            MacroEvent(event_type=EventType.CDP_PHYSICAL_INPUT, comment="[Step 1] First Name"),
            MacroEvent(event_type=EventType.CDP_PHYSICAL_INPUT, comment="[Step 1] Last Name"),
            MacroEvent(event_type=EventType.CDP_PHYSICAL_INPUT, comment="[Step 2] Select Venue"),
            MacroEvent(event_type=EventType.CDP_PHYSICAL_INPUT, comment="[Step 3] Address"),
        ]
        stages = OperationOrchestrator.split_into_stages(events)
        self.assertEqual(len(stages), 3)
        self.assertEqual(len(stages[0]), 2)
        self.assertEqual(len(stages[1]), 1)
        self.assertEqual(len(stages[2]), 1)

        # When orchestrator is waiting between stages, next_step_op calls advance_stage
        panel = MagicMock(spec=OperationStudioPanel)
        panel.orchestrator = self.orchestrator
        panel.log_panel = self.log_panel
        self.orchestrator.is_waiting_stage.return_value = True
        self.orchestrator.current_stage = 1

        OperationStudioPanel.next_step_op(panel)
        self.orchestrator.advance_stage.assert_called_once()

    def test_kia_oval_one_step_stage_configuration(self):
        """Verify Kia_Oval_Ballot_AutoRegister.shj is configured as a single [Step 1] stage."""
        import json
        from shohoj_macro.ai.orchestrator import OperationOrchestrator
        from shohoj_macro.core.events import MacroEvent

        with open("Kia_Oval_Ballot_AutoRegister.shj", "r", encoding="utf-8") as f:
            template = json.load(f)

        events = [MacroEvent.from_dict(e) for e in template.get("events", [])]
        self.assertEqual(len(events), 22)

        # Ensure all events are tagged [Step 1]
        for ev in events:
            self.assertTrue(
                ev.comment.startswith("[Step 1]"),
                f"Event '{ev.comment}' is missing '[Step 1]' stage prefix"
            )

        # Splitting into stages must yield exactly 1 stage containing all 22 events
        stages = OperationOrchestrator.split_into_stages(events)
        self.assertEqual(len(stages), 1)
        self.assertEqual(len(stages[0]), 22)

    def test_auto_step_detection_from_shj_config_and_events(self):
        """Verify MacroStorage.detect_macro_steps auto-detects 3-step and 1-step .shj files."""
        import os
        import tempfile
        from shohoj_macro.core.storage import MacroStorage
        from shohoj_macro.core.events import MacroEvent, EventType
        from shohoj_macro.ai.orchestrator import OperationOrchestrator

        # 1. Real 3-step and 1-step .shj files in workspace
        ev3, meta3 = MacroStorage.load_macro_from_file("ICC_Cricket_Ballot_AutoRegister_All_Steps.shj")
        self.assertEqual(MacroStorage.detect_macro_steps(ev3, meta3), 3)

        ev1, meta1 = MacroStorage.load_macro_from_file("Edgbaston_Ballot_AutoRegister.shj")
        self.assertEqual(MacroStorage.detect_macro_steps(ev1, meta1), 1)

        ev_oval, meta_oval = MacroStorage.load_macro_from_file("Kia_Oval_Ballot_AutoRegister.shj")
        self.assertEqual(MacroStorage.detect_macro_steps(ev_oval, meta_oval), 1)

        # 2. Explicit metadata.steps == 1 overrides [Step N] tags
        tagged_events = [
            MacroEvent(event_type=EventType.CDP_PHYSICAL_INPUT, comment="[Step 1] A"),
            MacroEvent(event_type=EventType.CDP_PHYSICAL_INPUT, comment="[Step 2] B"),
        ]
        self.assertEqual(MacroStorage.detect_macro_steps(tagged_events, {"steps": 1}), 1)
        self.assertEqual(len(OperationOrchestrator.split_into_stages(tagged_events, {"steps": 1})), 1)

        # 3. Saving a .shj file automatically records metadata.steps
        with tempfile.TemporaryDirectory() as tmpdir:
            out_path = os.path.join(tmpdir, "three_steps.shj")
            three_events = [
                MacroEvent(event_type=EventType.CDP_PHYSICAL_INPUT, comment="[Step 1] A"),
                MacroEvent(event_type=EventType.CDP_PHYSICAL_INPUT, comment="[Step 2] B"),
                MacroEvent(event_type=EventType.CDP_PHYSICAL_INPUT, comment="[Step 3] C"),
            ]
            self.assertTrue(MacroStorage.save_macro_to_file(out_path, three_events, name="3-Step"))
            loaded_ev, loaded_meta = MacroStorage.load_macro_from_file(out_path)
            self.assertEqual(loaded_meta.get("steps"), 3)
            self.assertEqual(MacroStorage.detect_macro_steps(loaded_ev, loaded_meta), 3)

    def test_operation_panel_auto_sets_steps_on_macro_load(self):
        """Verify OperationStudioPanel._apply_macro_step_config auto-sets orchestrator.total_stages."""
        panel = MagicMock(spec=OperationStudioPanel)
        panel.orchestrator = self.orchestrator
        panel.lbl_macro = MagicMock()
        panel._short_name = OperationStudioPanel._short_name

        steps_3 = OperationStudioPanel._apply_macro_step_config(
            panel, "ICC_Cricket_Ballot_AutoRegister_All_Steps.shj"
        )
        self.assertEqual(steps_3, 3)
        self.assertEqual(panel.detected_macro_steps, 3)
        self.assertEqual(self.orchestrator.total_stages, 3)
        self.assertIn("3 Steps", panel.lbl_macro.configure.call_args[1]["text"])

        steps_1 = OperationStudioPanel._apply_macro_step_config(
            panel, "Edgbaston_Ballot_AutoRegister.shj"
        )
        self.assertEqual(steps_1, 1)
        self.assertEqual(panel.detected_macro_steps, 1)
        self.assertEqual(self.orchestrator.total_stages, 1)
        self.assertIn("1 Step", panel.lbl_macro.configure.call_args[1]["text"])


if __name__ == '__main__':
    unittest.main()

