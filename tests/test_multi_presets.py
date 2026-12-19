import os
import tempfile
import unittest

from shohoj_macro.ai.orchestrator import OperationOrchestrator
from shohoj_macro.core.events import EventType, MacroEvent
from shohoj_macro.core.storage import MacroStorage
from shohoj_macro.gui.web_app import WebBridgeAPI


class DummyExcel:
    def get_row_count(self):
        return 2

    def get_row_data(self, idx):
        return {"Name": f"User {idx + 1}", "Status": ""}

    def interpolate_text(self, text, idx):
        return text.replace("{{Name}}", f"User {idx + 1}")

    def mark_row_status(self, idx, col, val):
        pass


class DummyPlayer:
    def __init__(self):
        self.csv_engine = None
        self.loaded = []

    def load_events(self, events):
        self.loaded = list(events)

    def stop(self):
        pass


class TestMultiPresets(unittest.TestCase):
    def _write_shj(self, directory: str, filename: str, name: str, text_val: str) -> str:
        path = os.path.join(directory, filename)
        events = [
            MacroEvent(event_type=EventType.TEXT_TYPE, text=text_val, comment=f"[Step 1] Type {text_val}"),
            MacroEvent(event_type=EventType.TEXT_TYPE, text="{{Name}}", comment="[Step 2] Type Name"),
        ]
        MacroStorage.save_macro_to_file(path, events, name=name)
        return path

    def test_orchestrator_live_preset_switch(self):
        with tempfile.TemporaryDirectory() as tmp:
            p1 = self._write_shj(tmp, "preset_a.shj", "Preset A", "ALPHA")
            p2 = self._write_shj(tmp, "preset_b.shj", "Preset B", "BETA")

            orch = OperationOrchestrator(
                excel_engine=DummyExcel(),
                proxy_manager=None,
                nst_controller=None,
                macro_player=DummyPlayer(),
                ai_client=None,
                captcha_solver=None,
                cdp_bridge=None,
            )
            orch._is_running = True

            self.assertTrue(orch.switch_active_macro(p1, enabled_steps=[1, 2]))
            evs1, meta1, en1, v1 = orch._get_active_macro_snapshot([])
            self.assertEqual(meta1["name"], "Preset A")
            self.assertEqual(evs1[0].text, "ALPHA")
            self.assertEqual(en1, [1, 2])

            self.assertTrue(orch.switch_active_macro(p2, enabled_steps=[1]))
            evs2, meta2, en2, v2 = orch._get_active_macro_snapshot([])
            self.assertEqual(meta2["name"], "Preset B")
            self.assertEqual(evs2[0].text, "BETA")
            self.assertEqual(en2, [1])
            self.assertGreater(v2, v1)

    def test_webapp_multi_preset_add_select_remove(self):
        with tempfile.TemporaryDirectory() as tmp:
            p1 = self._write_shj(tmp, "one.shj", "One", "FIRST")
            p2 = self._write_shj(tmp, "two.shj", "Two", "SECOND")

            api = WebBridgeAPI(start_services=False)
            api.macro_presets = []
            api.current_macro_path = ""

            res1 = api.add_preset_path(p1, activate=True)
            self.assertTrue(res1["ok"])
            self.assertEqual(api.current_macro_name, "One")

            # Add second preset without switching yet
            res2 = api.add_preset_path(p2, activate=False)
            self.assertTrue(res2["ok"])
            self.assertEqual(len(res2["presets"]), 2)
            self.assertEqual(api.current_macro_name, "One")

            # Simulate running operation and live switch to Preset Two
            api.orchestrator._is_running = True
            sw = api.select_preset(p2)
            self.assertTrue(sw["ok"])
            self.assertTrue(sw["live_switched"])
            self.assertEqual(api.current_macro_name, "Two")
            evs, meta, _, _ = api.orchestrator._get_active_macro_snapshot([])
            self.assertEqual(meta["name"], "Two")
            self.assertEqual(evs[0].text, "SECOND")

            # Active preset flags match
            active_names = [p["name"] for p in sw["presets"] if p["active"]]
            self.assertEqual(active_names, ["Two"])

            # Removing active preset falls back to remaining preset
            rm = api.remove_preset(p2)
            self.assertTrue(rm["ok"])
            self.assertEqual(len(rm["presets"]), 1)
            self.assertEqual(api.current_macro_name, "One")


if __name__ == "__main__":
    unittest.main()
