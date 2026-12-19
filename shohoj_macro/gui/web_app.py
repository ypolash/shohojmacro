"""
ShohojMacro v4.0 — Tessel-Inspired Frosted-Glass WebView Studio
Bridges Python core automation engines to a modern HTML/CSS/JS UI via pywebview.
"""

import json
import os
import re
import sys
import threading
import time
import webbrowser
from typing import Any, Dict, List, Optional

import webview

from shohoj_macro.core.events import MacroEvent, EventType
from shohoj_macro.core.recorder import MacroRecorder
from shohoj_macro.core.player import MacroPlayer, PlaybackState
from shohoj_macro.core.storage import MacroStorage
from shohoj_macro.core.exporter import MacroExporter
from shohoj_macro.core.hotkeys import GlobalHotkeyManager
from shohoj_macro.core.browser_bridge import BrowserBridgeServer
from shohoj_macro.core.settings_manager import SettingsManager
from shohoj_macro.core.proxy_manager import ProxySessionManager
from shohoj_macro.core.updater import UpdateChecker
from shohoj_macro.ai.openrouter_client import OpenRouterClient
from shohoj_macro.ai.captcha_solver import ReCaptchaSolver
from shohoj_macro.ai.orchestrator import OperationOrchestrator
from shohoj_macro.utils.dpi_helper import init_dpi_awareness
from shohoj_macro.version import __app_name__, __version__, __author__, __username__


def _find_ballot_config_dir() -> str:
    candidates = [
        os.path.join(os.getcwd(), "Ballot Config"),
        os.path.join(os.path.dirname(sys.executable), "Ballot Config"),
        os.path.abspath(os.path.join(os.getcwd(), "..", "..", "Ballot Config")),
        os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "..", "Ballot Config")),
    ]
    for path in candidates:
        if os.path.isdir(path):
            return path
    return ""


def _resolve_web_dir() -> str:
    if getattr(sys, "frozen", False) and hasattr(sys, "_MEIPASS"):
        candidate = os.path.join(sys._MEIPASS, "shohoj_macro", "gui", "web")
        if os.path.isdir(candidate):
            return candidate
    return os.path.join(os.path.dirname(os.path.abspath(__file__)), "web")


class WebBridgeAPI:
    """Exposed to JavaScript as window.pywebview.api."""

    def __init__(self, start_services: bool = True):
        self._window: Optional[webview.Window] = None
        self.events: List[MacroEvent] = []
        self.current_macro_path: str = ""
        self.current_macro_name: str = "Untitled Macro"
        self.current_macro_steps: int = 1
        self.current_macro_meta: Dict[str, Any] = {}
        self.enabled_steps: List[int] = []
        self.macro_presets: List[str] = []
        self._preset_meta_cache: Dict[str, Dict[str, Any]] = {}
        self.current_dataset_path: str = ""
        self.logs: List[Dict[str, str]] = []
        self.browser_connected: bool = False
        self.is_recording: bool = False
        self.is_playing: bool = False
        self.pending_update: Optional[Dict[str, Any]] = None
        self._update_cancel_event: Optional[threading.Event] = None
        self._update_downloading: bool = False

        self.settings_mgr = SettingsManager()

        # Core Engines
        self.recorder = MacroRecorder(on_event_recorded=self._on_event_recorded)
        self.player = MacroPlayer(
            on_step_started=self._on_step_started,
            on_loop_completed=self._on_loop_completed,
            on_playback_finished=self._on_playback_finished,
            on_log_message=self._on_log_message,
        )
        self.hotkeys = GlobalHotkeyManager(
            on_toggle_record=lambda: self._emit("hotkeyRecord", {}),
            on_toggle_play=lambda: self._emit("hotkeyPlay", {}),
            on_emergency_stop=lambda: self.stop_all(),
        )
        self.browser_bridge = BrowserBridgeServer()
        self.browser_bridge.on_element_picked = self._on_browser_element_picked
        self.browser_bridge.on_status_change = self._on_browser_status_change

        proxy_dir = os.path.join(os.getcwd(), "proxies")
        os.makedirs(proxy_dir, exist_ok=True)
        self.proxy_manager = ProxySessionManager(proxy_dir=proxy_dir)
        self.ai_client = OpenRouterClient()
        self.captcha_solver = ReCaptchaSolver(self.player.cdp_bridge, self.ai_client)

        self.orchestrator = OperationOrchestrator(
            excel_engine=self.player.csv_engine,
            proxy_manager=self.proxy_manager,
            nst_controller=self.player.nst_controller,
            macro_player=self.player,
            ai_client=self.ai_client,
            captcha_solver=self.captcha_solver,
            cdp_bridge=self.player.cdp_bridge,
        )
        self.orchestrator.on_log = self._on_log_message
        self.orchestrator.on_execution_state_change = self._on_op_state_change
        self.player.csv_engine.on_status_change = self._on_dataset_status_change

        # Restore workspace presets & last active macro if available
        saved_presets = self.settings_mgr.config.get("state", {}).get("macro_presets", [])
        if isinstance(saved_presets, list):
            for p in saved_presets:
                if isinstance(p, str) and p and os.path.exists(p):
                    norm_p = os.path.normpath(p)
                    if norm_p not in self.macro_presets:
                        self.macro_presets.append(norm_p)

        last_macro = self.settings_mgr.config.get("state", {}).get("last_macro_path")
        if last_macro and os.path.exists(last_macro):
            try:
                self._load_macro_internal(last_macro)
            except Exception:
                pass
        elif self.macro_presets:
            try:
                self._load_macro_internal(self.macro_presets[0])
            except Exception:
                pass

        # Restore last saved sheet snapshot first (preserves exact rows & statuses across restarts)
        restored = self._restore_dataset_snapshot(reconnect_gsheets=start_services)
        if not restored:
            # Fallback: restore from last Google Sheet or local dataset path
            last_source = self.settings_mgr.config.get("state", {}).get("last_dataset_source", "local")
            if last_source == "gsheets":
                gs_cfg = self.settings_mgr.config.get("gsheets", {})
                gs_url = gs_cfg.get("sheet_url", "")
                gs_creds = gs_cfg.get("credentials_path", "")
                gs_ws = gs_cfg.get("worksheet_name", "")
                if gs_url and gs_creds and os.path.exists(gs_creds):
                    try:
                        ok, _ = self.player.csv_engine.load_google_sheet(gs_url, gs_creds, gs_ws)
                        if ok:
                            self.current_dataset_path = self.player.csv_engine.filepath or ""
                    except Exception:
                        pass
            else:
                last_dataset = self.settings_mgr.config.get("state", {}).get("last_dataset_path")
                if last_dataset and os.path.exists(last_dataset):
                    try:
                        res = self.player.csv_engine.load_file(last_dataset)
                        ok = res[0] if isinstance(res, tuple) else bool(res)
                        if ok:
                            self.current_dataset_path = last_dataset
                    except Exception:
                        pass

        if start_services:
            self.hotkeys.start()
            self.browser_bridge.start()
            UpdateChecker.check_for_updates_async(self._on_update_check_result)

        self._append_log(f"Welcome to {__app_name__} v{__version__} by {__author__}", "SUCCESS")

    def attach_window(self, window: webview.Window):
        self._window = window

    def shutdown(self):
        try:
            self._save_dataset_snapshot()
        except Exception:
            pass
        try:
            self.hotkeys.stop()
        except Exception:
            pass
        try:
            self.browser_bridge.stop()
        except Exception:
            pass
        try:
            self.orchestrator.stop()
        except Exception:
            pass

    def _dataset_snapshot_path(self) -> str:
        base_dir = os.path.dirname(self.settings_mgr.settings_file)
        return os.path.join(base_dir, "last_dataset_snapshot.json")

    def _save_dataset_snapshot(self):
        eng = getattr(self.player, "csv_engine", None)
        if not eng or not getattr(eng, "rows", None):
            return
        payload = {
            "filepath": getattr(eng, "filepath", "") or self.current_dataset_path or "",
            "source_type": getattr(eng, "source_type", "local") or "local",
            "headers": list(getattr(eng, "headers", []) or []),
            "rows": [dict(r) for r in eng.rows],
        }
        snap_path = self._dataset_snapshot_path()
        tmp_path = snap_path + ".tmp"
        with open(tmp_path, "w", encoding="utf-8") as f:
            json.dump(payload, f, ensure_ascii=False)
        os.replace(tmp_path, snap_path)

    def _restore_dataset_snapshot(self, reconnect_gsheets: bool = True) -> bool:
        snap_path = self._dataset_snapshot_path()
        if not os.path.exists(snap_path):
            return False
        try:
            with open(snap_path, "r", encoding="utf-8") as f:
                payload = json.load(f)
            rows = payload.get("rows") or []
            headers = payload.get("headers") or []
            if not rows or not headers:
                return False
            eng = self.player.csv_engine
            eng.headers = list(headers)
            eng.rows = [dict(r) for r in rows]
            eng.filepath = payload.get("filepath") or ""
            eng.source_type = payload.get("source_type", "local") or "local"
            eng.current_row_idx = 0
            eng.is_loaded = True
            self.current_dataset_path = eng.filepath

            if eng.source_type == "gsheets" and reconnect_gsheets:
                gs_cfg = self.settings_mgr.config.get("gsheets", {})
                gs_url = gs_cfg.get("sheet_url", "")
                gs_creds = gs_cfg.get("credentials_path", "")
                gs_ws = gs_cfg.get("worksheet_name", "")
                if gs_url and gs_creds and os.path.exists(gs_creds):
                    def _reconnect():
                        try:
                            from shohoj_macro.core.gsheets_sync import GoogleSheetsClient
                            client = GoogleSheetsClient()
                            ok, _, _, _ = client.connect_and_load(gs_url, gs_creds, gs_ws)
                            if ok:
                                eng.gsheet_client = client
                        except Exception:
                            pass
                    threading.Thread(target=_reconnect, daemon=True).start()
            return True
        except Exception:
            return False

    def _on_dataset_status_change(self, *_):
        try:
            self._save_dataset_snapshot()
        except Exception:
            pass
        self._emit("datasetUpdated", self._get_dataset_snapshot())

    def _emit(self, event_name: str, payload: Any):
        if not self._window:
            return
        try:
            js = f"window.__shohojEmit && window.__shohojEmit({json.dumps(event_name)}, {json.dumps(payload)})"
            self._window.evaluate_js(js)
        except Exception:
            pass

    def _append_log(self, msg: str, level: str = "INFO"):
        entry = {"time": time.strftime("%H:%M:%S"), "level": level, "msg": str(msg)}
        self.logs.append(entry)
        if len(self.logs) > 250:
            self.logs = self.logs[-250:]
        self._emit("log", entry)

    # --- Core Callbacks ---
    def _on_event_recorded(self, ev: MacroEvent):
        self.events.append(ev)
        self._emit("eventRecorded", self._serialize_event(ev, len(self.events) - 1))

    def _on_step_started(self, step_idx: int, ev: MacroEvent):
        self._emit("stepStarted", {"index": step_idx, "summary": ev.get_summary()})

    def _on_loop_completed(self, current: int, total: int):
        self._emit("loopCompleted", {"current": current, "total": total})

    def _on_playback_finished(self, success: bool, err: str):
        self.is_playing = False
        self._emit("playbackFinished", {"success": success, "error": err or ""})

    def _on_log_message(self, msg: str, level: str = "INFO"):
        self._append_log(msg, level)

    def _on_browser_element_picked(self, data: dict):
        ev = MacroEvent(
            event_type=EventType.DOM_CLICK if data.get("action") != "type" else EventType.DOM_TYPE,
            selector=data.get("selector", ""),
            value=data.get("value", ""),
            delay_ms=120,
        )
        self.events.append(ev)
        self._emit("eventRecorded", self._serialize_event(ev, len(self.events) - 1))
        self._append_log(f"Picked element: {ev.selector}", "SUCCESS")

    def _on_browser_status_change(self, connected: bool):
        self.browser_connected = bool(connected)
        self._emit("browserStatus", {"connected": self.browser_connected})

    def _on_op_state_change(self, state: str, curr_row: int = 0, tot_rows: int = 0):
        self._emit("opState", {"state": state, "curr_row": curr_row, "tot_rows": tot_rows})
        self._emit("datasetUpdated", self._get_dataset_snapshot())

    # --- Serialization Helpers ---
    @staticmethod
    def _serialize_event(ev: MacroEvent, idx: int) -> Dict[str, Any]:
        return {
            "index": idx,
            "type": ev.event_type.name if hasattr(ev.event_type, "name") else str(ev.event_type),
            "summary": ev.get_summary(),
            "delay_ms": getattr(ev, "delay_ms", 100),
            "enabled": getattr(ev, "enabled", True),
            "selector": getattr(ev, "selector", "") or "",
            "value": getattr(ev, "value", "") or "",
        }

    def _get_dataset_snapshot(self) -> Dict[str, Any]:
        eng = self.player.csv_engine
        total = eng.get_row_count() if eng else 0
        rows_preview = []
        done = 0
        active_profiles = getattr(self.orchestrator, "active_row_profiles", {}) or {}
        is_csv = hasattr(eng, "rows")
        if eng and total > 0:
            if is_csv:
                indices = range(0, total)
            else:
                indices = range(2, total + 1)
            for idx in indices:
                display_row = (idx + 1) if is_csv else idx
                row_data = eng.get_row_data(idx) or {}
                status_val = str(row_data.get("Status", row_data.get("status", "PENDING"))).strip()
                if status_val.upper() in ("COMPLETE", "COMPLETED", "DONE", "CONFIRMED", "POLASH", "SUCCESS"):
                    done += 1
                rows_preview.append({
                    "row": display_row,
                    "data": row_data,
                    "status": status_val or "PENDING",
                    "profile": active_profiles.get(display_row, ""),
                })
        ds_name = "No dataset loaded"
        if self.current_dataset_path:
            if str(self.current_dataset_path).startswith("gsheet://"):
                ds_name = str(self.current_dataset_path).replace("gsheet://", "GSheet: ")
            else:
                ds_name = os.path.basename(self.current_dataset_path)
        return {
            "path": self.current_dataset_path,
            "name": ds_name,
            "source_type": getattr(eng, "source_type", "local") if eng else "local",
            "total": total,
            "done": done,
            "pending": max(0, total - done),
            "headers": list(getattr(eng, "headers", []) or []) if eng else [],
            "rows": rows_preview,
        }

    def _list_profiles(self) -> List[Dict[str, str]]:
        profiles = []
        cfg_dir = _find_ballot_config_dir()
        if cfg_dir:
            for fname in sorted(os.listdir(cfg_dir)):
                if fname.lower().endswith(".shj"):
                    profiles.append({
                        "name": fname[:-4].replace("_", " "),
                        "filename": fname,
                        "path": os.path.join(cfg_dir, fname),
                    })
        return profiles[:12]

    def _get_macro_steps_info(self) -> List[Dict[str, Any]]:
        if not self.events:
            return []
        stages = OperationOrchestrator.split_into_stages(self.events, metadata=self.current_macro_meta)
        enabled_set = set(self.enabled_steps) if self.enabled_steps else set(range(1, len(stages) + 1))
        info: List[Dict[str, Any]] = []
        for idx, stg in enumerate(stages, start=1):
            actions: List[str] = []
            for ev in stg:
                raw_comment = (getattr(ev, "comment", "") or "").strip()
                cleaned = re.sub(r"^\s*\[\s*step\s*\d+\s*\]\s*", "", raw_comment, flags=re.IGNORECASE).strip()
                item_label = cleaned or ev.get_summary()
                if item_label and item_label not in actions:
                    actions.append(item_label)
            summary = " • ".join(actions) if actions else f"Step {idx}"
            is_enabled = idx in enabled_set
            info.append({
                "step": idx,
                "label": f"Step {idx}",
                "summary": summary,
                "actions": actions,
                "action_count": len(stg),
                "enabled": is_enabled,
                "frozen": not is_enabled,
            })
        return info

    def _save_presets_state(self):
        state_cfg = self.settings_mgr.config.setdefault("state", {})
        state_cfg["macro_presets"] = list(self.macro_presets)
        self.settings_mgr.save()

    def _register_preset_path(self, path: str) -> bool:
        if not path:
            return False
        norm_p = os.path.normpath(path)
        if norm_p not in self.macro_presets:
            self.macro_presets.append(norm_p)
            self._save_presets_state()
            return True
        return False

    def _get_preset_meta(self, path: str) -> Optional[Dict[str, Any]]:
        if not path or not os.path.exists(path):
            return None
        norm_p = os.path.normpath(path)
        try:
            mtime = os.path.getmtime(norm_p)
        except OSError:
            return None
        cached = self._preset_meta_cache.get(norm_p)
        if cached and cached.get("mtime") == mtime:
            return cached
        try:
            events, meta = MacroStorage.load_macro_from_file(norm_p)
            stages = OperationOrchestrator.split_into_stages(events, metadata=meta or {})
            steps = max(MacroStorage.detect_macro_steps(events, meta or {}), len(stages))
            name = (meta or {}).get("name") or os.path.splitext(os.path.basename(norm_p))[0]
            info = {
                "mtime": mtime,
                "name": name,
                "filename": os.path.basename(norm_p),
                "steps": steps,
                "stage_count": len(stages),
                "action_count": len(events),
            }
            self._preset_meta_cache[norm_p] = info
            return info
        except Exception:
            return {
                "mtime": mtime,
                "name": os.path.splitext(os.path.basename(norm_p))[0],
                "filename": os.path.basename(norm_p),
                "steps": 1,
                "stage_count": 1,
                "action_count": 0,
            }

    def _serialize_presets(self) -> List[Dict[str, Any]]:
        active_norm = os.path.normpath(self.current_macro_path) if self.current_macro_path else ""
        step_cfgs = self.settings_mgr.config.get("macro_step_config", {})
        items: List[Dict[str, Any]] = []
        valid_paths: List[str] = []
        for p in self.macro_presets:
            norm_p = os.path.normpath(p)
            if not os.path.exists(norm_p):
                continue
            valid_paths.append(norm_p)
            meta = self._get_preset_meta(norm_p)
            if not meta:
                continue
            stage_count = max(1, int(meta.get("stage_count") or 1))
            saved_cfg = step_cfgs.get(norm_p)
            if isinstance(saved_cfg, list) and saved_cfg:
                enabled = sorted(set(
                    int(s) for s in saved_cfg
                    if isinstance(s, (int, str)) and str(s).isdigit() and 1 <= int(s) <= stage_count
                )) or list(range(1, stage_count + 1))
            else:
                enabled = list(range(1, stage_count + 1))
            items.append({
                "path": norm_p,
                "name": meta["name"],
                "filename": meta["filename"],
                "steps": meta["steps"],
                "enabled_steps": enabled,
                "action_count": meta["action_count"],
                "active": bool(active_norm and norm_p == active_norm),
            })
        if len(valid_paths) != len(self.macro_presets):
            self.macro_presets = valid_paths
            self._save_presets_state()
        return items

    def _serialize_macro_payload(self) -> Dict[str, Any]:
        return {
            "name": self.current_macro_name,
            "path": self.current_macro_path,
            "steps": self.current_macro_steps,
            "enabled_steps": list(self.enabled_steps),
            "steps_info": self._get_macro_steps_info(),
            "events": [self._serialize_event(ev, i) for i, ev in enumerate(self.events)],
        }

    def _load_macro_internal(self, path: str):
        norm_path = os.path.normpath(path)
        events, meta = MacroStorage.load_macro_from_file(norm_path)
        self.events = list(events)
        self.current_macro_path = norm_path
        self.current_macro_meta = meta or {}
        self.current_macro_name = self.current_macro_meta.get("name", os.path.splitext(os.path.basename(norm_path))[0])
        stages = OperationOrchestrator.split_into_stages(self.events, metadata=self.current_macro_meta)
        self.current_macro_steps = max(MacroStorage.detect_macro_steps(self.events, self.current_macro_meta), len(stages))

        saved_cfg = self.settings_mgr.config.get("macro_step_config", {}).get(norm_path)
        valid_all = list(range(1, len(stages) + 1))
        if isinstance(saved_cfg, list) and saved_cfg:
            filtered = [int(s) for s in saved_cfg if isinstance(s, (int, str)) and str(s).isdigit() and 1 <= int(s) <= len(stages)]
            self.enabled_steps = sorted(set(filtered)) if filtered else valid_all
        else:
            self.enabled_steps = valid_all

        if norm_path not in self.macro_presets:
            self.macro_presets.append(norm_path)

        # Keep preset cache fresh
        try:
            self._preset_meta_cache[norm_path] = {
                "mtime": os.path.getmtime(norm_path),
                "name": self.current_macro_name,
                "filename": os.path.basename(norm_path),
                "steps": self.current_macro_steps,
                "stage_count": len(stages),
                "action_count": len(self.events),
            }
        except OSError:
            pass

        # Hot-swap preset in orchestrator so switching works even while running
        if hasattr(self.orchestrator, "switch_active_macro"):
            self.orchestrator.switch_active_macro(
                norm_path,
                enabled_steps=list(self.enabled_steps),
                events=self.events,
                metadata=self.current_macro_meta,
            )
        else:
            self.orchestrator.enabled_steps = list(self.enabled_steps)
            self.orchestrator.total_stages = len(self.enabled_steps)

        self.player.load_events(self.events)
        state_cfg = self.settings_mgr.config.setdefault("state", {})
        state_cfg["last_macro_path"] = norm_path
        state_cfg["macro_presets"] = list(self.macro_presets)
        self.settings_mgr.save()

    # --- JS-Callable API ---
    def get_initial_state(self) -> Dict[str, Any]:
        saved_theme = self.settings_mgr.get("ui", "theme", "light")
        return {
            "app_name": __app_name__,
            "version": __version__,
            "author": __author__,
            "theme": "light" if str(saved_theme).lower() != "dark" else "dark",
            "macro": self._serialize_macro_payload(),
            "presets": self._serialize_presets(),
            "dataset": self._get_dataset_snapshot(),
            "profiles": self._list_profiles(),
            "logs": self.logs[-80:],
            "browser_connected": self.browser_connected,
            "pending_update": self.pending_update,
            "ai": {
                "model": self.settings_mgr.get("ai", "model", "google/gemini-2.0-flash-001"),
                "has_key": bool(self.settings_mgr.get("ai", "api_key", "")),
            },
            "gsheets": {
                "credentials_path": self.settings_mgr.get("gsheets", "credentials_path", ""),
                "sheet_url": self.settings_mgr.get("gsheets", "sheet_url", ""),
                "worksheet_name": self.settings_mgr.get("gsheets", "worksheet_name", ""),
            },
        }

    def set_theme(self, mode: str) -> Dict[str, Any]:
        norm = "dark" if str(mode).lower() == "dark" else "light"
        self.settings_mgr.set("ui", "theme", norm)
        return {"theme": norm}

    def toggle_record(self, mode: str = "ALL") -> Dict[str, Any]:
        if not self.is_recording:
            self.is_recording = True
            self.recorder.start(mode=mode)
            self._append_log(f"Recording started ({mode})", "INFO")
        else:
            recorded = self.recorder.stop()
            self.is_recording = False
            self.events = list(recorded) if recorded else self.events
            self._append_log(f"Recording stopped ({len(self.events)} steps)", "SUCCESS")
        return {
            "recording": self.is_recording,
            "events": [self._serialize_event(ev, i) for i, ev in enumerate(self.events)],
        }

    def toggle_play(self, loops: int = 1, speed: float = 1.0) -> Dict[str, Any]:
        if self.is_playing:
            self.player.stop()
            self.is_playing = False
            self._append_log("Playback stopped", "WARN")
        else:
            if not self.events:
                self._append_log("No macro steps to play", "WARN")
                return {"playing": False, "error": "No steps loaded"}
            stages = OperationOrchestrator.split_into_stages(self.events, metadata=self.current_macro_meta)
            active_pairs = OperationOrchestrator.filter_enabled_stages(stages, self.enabled_steps)
            events_to_play = [ev for _, stg in active_pairs for ev in stg]
            self.is_playing = True
            self.player.play(events=events_to_play, loops=max(1, int(loops)), speed=float(speed))
            self._append_log(f"Playback started ({len(events_to_play)} actions @ {speed}x)", "INFO")
        return {"playing": self.is_playing}

    def stop_all(self) -> Dict[str, Any]:
        if self.is_recording:
            self.recorder.stop()
            self.is_recording = False
        if self.is_playing:
            self.player.stop()
            self.is_playing = False
        self.orchestrator.stop()
        self._append_log("Emergency Stop triggered", "WARN")
        return {"recording": False, "playing": False}

    def load_macro_path(self, path: str) -> Dict[str, Any]:
        if not path or not os.path.exists(path):
            return {"ok": False, "error": "File not found"}
        was_running = bool(getattr(self.orchestrator, "_is_running", False))
        self._load_macro_internal(path)
        step_lbl = f"{self.current_macro_steps} Step{'s' if self.current_macro_steps > 1 else ''}"
        if was_running:
            self._append_log(f"Active preset switched to '{self.current_macro_name}' ({step_lbl}, {len(self.events)} actions) — live update applied", "SUCCESS")
        else:
            self._append_log(f"Loaded '{self.current_macro_name}' (Auto-configured {step_lbl}, {len(self.events)} actions)", "SUCCESS")
        presets = self._serialize_presets()
        macro_payload = self._serialize_macro_payload()
        self._emit("presetsUpdated", {"presets": presets, "active_path": self.current_macro_path})
        self._emit("macroUpdated", macro_payload)
        return {
            "ok": True,
            "macro": macro_payload,
            "presets": presets,
            "live_switched": was_running,
        }

    def get_presets(self) -> Dict[str, Any]:
        return {
            "ok": True,
            "presets": self._serialize_presets(),
            "active_path": self.current_macro_path,
            "running": bool(getattr(self.orchestrator, "_is_running", False)),
        }

    def add_preset_path(self, path: str, activate: bool = True) -> Dict[str, Any]:
        if not path or not os.path.exists(path):
            return {"ok": False, "error": "File not found"}
        norm_p = os.path.normpath(path)
        added = self._register_preset_path(norm_p)
        if activate:
            return self.select_preset(norm_p)
        presets = self._serialize_presets()
        self._emit("presetsUpdated", {"presets": presets, "active_path": self.current_macro_path})
        if added:
            meta = self._get_preset_meta(norm_p) or {}
            self._append_log(f"Added preset '{meta.get('name', os.path.basename(norm_p))}' to workspace", "SUCCESS")
        return {"ok": True, "added": added, "presets": presets}

    def import_presets_dialog(self) -> Dict[str, Any]:
        if not self._window:
            return {"ok": False}
        res = self._window.create_file_dialog(
            webview.OPEN_DIALOG,
            directory=_find_ballot_config_dir() or os.getcwd(),
            allow_multiple=True,
            file_types=("Shohoj Macro (*.shj)", "All files (*.*)"),
        )
        if not res:
            return {"ok": False, "cancelled": True}
        paths = list(res) if isinstance(res, (list, tuple)) else [res]
        valid = [os.path.normpath(p) for p in paths if isinstance(p, str) and p and os.path.exists(p)]
        if not valid:
            return {"ok": False, "error": "No valid .shj files selected."}
        added_count = 0
        for p in valid:
            if self._register_preset_path(p):
                added_count += 1
        # Activate the first newly selected preset (or keep current if none)
        target = valid[0]
        if len(valid) > 1:
            self._append_log(f"Imported {len(valid)} preset(s) into workspace ({added_count} new)", "SUCCESS")
        return self.select_preset(target)

    def select_preset(self, path: str) -> Dict[str, Any]:
        if not path or not os.path.exists(path):
            return {"ok": False, "error": "Preset file not found."}
        return self.load_macro_path(path)

    def remove_preset(self, path: str) -> Dict[str, Any]:
        if not path:
            return {"ok": False, "error": "Missing preset path."}
        norm_p = os.path.normpath(path)
        if norm_p not in self.macro_presets:
            return {"ok": False, "error": "Preset not found in workspace."}
        self.macro_presets = [p for p in self.macro_presets if os.path.normpath(p) != norm_p]
        self._preset_meta_cache.pop(norm_p, None)
        was_active = bool(self.current_macro_path and os.path.normpath(self.current_macro_path) == norm_p)
        if was_active:
            if self.macro_presets:
                self._load_macro_internal(self.macro_presets[0])
            else:
                self.current_macro_path = ""
                self.current_macro_name = "Untitled Macro"
                self.current_macro_meta = {}
                self.current_macro_steps = 1
                self.events = []
                self.enabled_steps = []
                self.player.load_events([])
                self.settings_mgr.config.setdefault("state", {})["last_macro_path"] = ""
        self._save_presets_state()
        presets = self._serialize_presets()
        macro_payload = self._serialize_macro_payload()
        self._emit("presetsUpdated", {"presets": presets, "active_path": self.current_macro_path})
        self._emit("macroUpdated", macro_payload)
        self._append_log(f"Removed preset '{os.path.basename(norm_p)}' from workspace", "INFO")
        return {"ok": True, "presets": presets, "macro": macro_payload}

    def open_macro_dialog(self) -> Dict[str, Any]:
        if not self._window:
            return {"ok": False}
        res = self._window.create_file_dialog(
            webview.OPEN_DIALOG,
            directory=_find_ballot_config_dir() or os.getcwd(),
            allow_multiple=True,
            file_types=("Shohoj Macro (*.shj)", "All files (*.*)"),
        )
        if res and len(res) > 0:
            paths = [os.path.normpath(p) for p in res if isinstance(p, str) and os.path.exists(p)]
            if not paths:
                return {"ok": False, "error": "No valid .shj files selected."}
            for p in paths:
                self._register_preset_path(p)
            if len(paths) > 1:
                self._append_log(f"Imported {len(paths)} preset(s) into workspace", "SUCCESS")
            return self.load_macro_path(paths[0])
        return {"ok": False, "cancelled": True}

    def get_macro_steps_config(self) -> Dict[str, Any]:
        return {
            "ok": True,
            "has_macro": bool(self.current_macro_path and self.events),
            "name": self.current_macro_name,
            "path": self.current_macro_path,
            "steps": self.current_macro_steps,
            "enabled_steps": list(self.enabled_steps),
            "steps_info": self._get_macro_steps_info(),
        }

    def set_macro_steps_config(self, enabled_steps: List[int]) -> Dict[str, Any]:
        if not self.events:
            return {"ok": False, "error": "Please load a .shj macro file first."}
        stages = OperationOrchestrator.split_into_stages(self.events, metadata=self.current_macro_meta)
        total = len(stages)
        valid = []
        for s in enabled_steps or []:
            try:
                num = int(s)
                if 1 <= num <= total and num not in valid:
                    valid.append(num)
            except (TypeError, ValueError):
                pass
        valid.sort()
        if not valid:
            return {"ok": False, "error": "Select at least 1 step to run."}

        self.enabled_steps = valid
        if hasattr(self.orchestrator, "switch_active_macro") and self.current_macro_path:
            self.orchestrator.switch_active_macro(
                self.current_macro_path,
                enabled_steps=list(valid),
                events=self.events,
                metadata=self.current_macro_meta,
            )
        else:
            self.orchestrator.enabled_steps = list(valid)
            self.orchestrator.total_stages = len(valid)
        if self.current_macro_path:
            norm_path = os.path.normpath(self.current_macro_path)
            self.settings_mgr.config.setdefault("macro_step_config", {})[norm_path] = valid
            self.settings_mgr.save()

        disabled = [i for i in range(1, total + 1) if i not in valid]
        if disabled:
            self._append_log(
                f"Macro step config: enabled {', '.join(str(x) for x in valid)} (disabled {', '.join(str(x) for x in disabled)})",
                "INFO",
            )
        else:
            self._append_log(f"Macro step config: all {total} step(s) enabled", "INFO")

        presets = self._serialize_presets()
        self._emit("presetsUpdated", {"presets": presets, "active_path": self.current_macro_path})

        return {
            "ok": True,
            "steps": self.current_macro_steps,
            "enabled_steps": list(self.enabled_steps),
            "steps_info": self._get_macro_steps_info(),
            "presets": presets,
        }

    def save_macro_dialog(self) -> Dict[str, Any]:
        if not self._window:
            return {"ok": False}
        res = self._window.create_file_dialog(
            webview.SAVE_DIALOG,
            directory=os.getcwd(),
            save_filename=f"{self.current_macro_name or 'macro'}.shj",
            file_types=("Shohoj Macro (*.shj)",),
        )
        if res:
            target = res[0] if isinstance(res, (list, tuple)) else res
            if not target.lower().endswith(".shj"):
                target += ".shj"
            MacroStorage.save_macro_to_file(self.events, target, name=os.path.splitext(os.path.basename(target))[0])
            norm_target = os.path.normpath(target)
            self.current_macro_path = norm_target
            self.current_macro_name = os.path.splitext(os.path.basename(norm_target))[0]
            self._register_preset_path(norm_target)
            presets = self._serialize_presets()
            self._emit("presetsUpdated", {"presets": presets, "active_path": self.current_macro_path})
            self._append_log(f"Saved macro to {norm_target}", "SUCCESS")
            return {"ok": True, "path": norm_target, "name": self.current_macro_name, "presets": presets}
        return {"ok": False, "cancelled": True}

    def get_macro_steps_config(self) -> Dict[str, Any]:
        return {
            "ok": True,
            "has_macro": bool(self.current_macro_path and self.events),
            "name": self.current_macro_name,
            "path": self.current_macro_path,
            "steps": self.current_macro_steps,
            "enabled_steps": list(self.enabled_steps),
            "steps_info": self._get_macro_steps_info(),
        }

    def set_macro_steps_config(self, enabled_steps: List[int]) -> Dict[str, Any]:
        if not self.events:
            return {"ok": False, "error": "Please load a .shj macro file first."}
        stages = OperationOrchestrator.split_into_stages(self.events, metadata=self.current_macro_meta)
        total = len(stages)
        valid = []
        for s in enabled_steps or []:
            try:
                num = int(s)
                if 1 <= num <= total and num not in valid:
                    valid.append(num)
            except (TypeError, ValueError):
                pass
        valid.sort()
        if not valid:
            return {"ok": False, "error": "Select at least 1 step to run."}

        self.enabled_steps = valid
        if hasattr(self.orchestrator, "switch_active_macro") and self.current_macro_path:
            self.orchestrator.switch_active_macro(
                self.current_macro_path,
                enabled_steps=list(valid),
                events=self.events,
                metadata=self.current_macro_meta,
            )
        else:
            self.orchestrator.enabled_steps = list(valid)
            self.orchestrator.total_stages = len(valid)
        if self.current_macro_path:
            norm_path = os.path.normpath(self.current_macro_path)
            self.settings_mgr.config.setdefault("macro_step_config", {})[norm_path] = valid
            self.settings_mgr.save()

        disabled = [i for i in range(1, total + 1) if i not in valid]
        if disabled:
            self._append_log(
                f"Macro step config: enabled {', '.join(str(x) for x in valid)} (disabled {', '.join(str(x) for x in disabled)})",
                "INFO",
            )
        else:
            self._append_log(f"Macro step config: all {total} step(s) enabled", "INFO")

        presets = self._serialize_presets()
        self._emit("presetsUpdated", {"presets": presets, "active_path": self.current_macro_path})

        return {
            "ok": True,
            "steps": self.current_macro_steps,
            "enabled_steps": list(self.enabled_steps),
            "steps_info": self._get_macro_steps_info(),
            "presets": presets,
        }

    def export_macro_dialog(self, fmt: str = "playwright") -> Dict[str, Any]:
        if not self._window:
            return {"ok": False}
        ext = ".py" if fmt in ("playwright", "pyautogui") else ".json"
        res = self._window.create_file_dialog(
            webview.SAVE_DIALOG,
            directory=os.getcwd(),
            save_filename=f"{self.current_macro_name or 'macro'}{ext}",
        )
        if res:
            target = res[0] if isinstance(res, (list, tuple)) else res
            MacroExporter.export(self.events, target, fmt=fmt)
            self._append_log(f"Exported macro ({fmt}) -> {target}", "SUCCESS")
            return {"ok": True, "path": target}
        return {"ok": False, "cancelled": True}

    def get_macro_steps_config(self) -> Dict[str, Any]:
        return {
            "ok": True,
            "has_macro": bool(self.current_macro_path and self.events),
            "name": self.current_macro_name,
            "path": self.current_macro_path,
            "steps": self.current_macro_steps,
            "enabled_steps": list(self.enabled_steps),
            "steps_info": self._get_macro_steps_info(),
        }

    def set_macro_steps_config(self, enabled_steps: List[int]) -> Dict[str, Any]:
        if not self.events:
            return {"ok": False, "error": "Please load a .shj macro file first."}
        stages = OperationOrchestrator.split_into_stages(self.events, metadata=self.current_macro_meta)
        total = len(stages)
        valid = []
        for s in enabled_steps or []:
            try:
                num = int(s)
                if 1 <= num <= total and num not in valid:
                    valid.append(num)
            except (TypeError, ValueError):
                pass
        valid.sort()
        if not valid:
            return {"ok": False, "error": "Select at least 1 step to run."}

        self.enabled_steps = valid
        if hasattr(self.orchestrator, "switch_active_macro") and self.current_macro_path:
            self.orchestrator.switch_active_macro(
                self.current_macro_path,
                enabled_steps=list(valid),
                events=self.events,
                metadata=self.current_macro_meta,
            )
        else:
            self.orchestrator.enabled_steps = list(valid)
            self.orchestrator.total_stages = len(valid)
        if self.current_macro_path:
            norm_path = os.path.normpath(self.current_macro_path)
            self.settings_mgr.config.setdefault("macro_step_config", {})[norm_path] = valid
            self.settings_mgr.save()

        disabled = [i for i in range(1, total + 1) if i not in valid]
        if disabled:
            self._append_log(
                f"Macro step config: enabled {', '.join(str(x) for x in valid)} (disabled {', '.join(str(x) for x in disabled)})",
                "INFO",
            )
        else:
            self._append_log(f"Macro step config: all {total} step(s) enabled", "INFO")

        presets = self._serialize_presets()
        self._emit("presetsUpdated", {"presets": presets, "active_path": self.current_macro_path})

        return {
            "ok": True,
            "steps": self.current_macro_steps,
            "enabled_steps": list(self.enabled_steps),
            "steps_info": self._get_macro_steps_info(),
            "presets": presets,
        }

    def toggle_event(self, idx: int) -> Dict[str, Any]:
        if 0 <= idx < len(self.events):
            self.events[idx].enabled = not getattr(self.events[idx], "enabled", True)
        return {"events": [self._serialize_event(ev, i) for i, ev in enumerate(self.events)]}

    def delete_event(self, idx: int) -> Dict[str, Any]:
        if 0 <= idx < len(self.events):
            self.events.pop(idx)
        return {"events": [self._serialize_event(ev, i) for i, ev in enumerate(self.events)]}

    def move_event(self, idx: int, direction: int) -> Dict[str, Any]:
        new_idx = idx + int(direction)
        if 0 <= idx < len(self.events) and 0 <= new_idx < len(self.events):
            self.events[idx], self.events[new_idx] = self.events[new_idx], self.events[idx]
        return {"events": [self._serialize_event(ev, i) for i, ev in enumerate(self.events)]}

    def clear_events(self) -> Dict[str, Any]:
        self.events.clear()
        return {"events": []}

    def open_dataset_dialog(self) -> Dict[str, Any]:
        if not self._window:
            return {"ok": False}
        default_dir = os.path.join(os.getcwd(), "Ballot CSV")
        if not os.path.isdir(default_dir):
            default_dir = os.getcwd()
        res = self._window.create_file_dialog(
            webview.OPEN_DIALOG,
            directory=default_dir,
            file_types=("Dataset (*.csv;*.xlsx)", "All files (*.*)"),
        )
        if res and len(res) > 0:
            path = res[0]
            load_res = self.player.csv_engine.load_file(path)
            ok = load_res[0] if isinstance(load_res, tuple) else bool(load_res)
            if ok:
                self.current_dataset_path = path
                self.settings_mgr.set("state", "last_dataset_path", path)
                self.settings_mgr.set("state", "last_dataset_source", "local")
                self._save_dataset_snapshot()
                snap = self._get_dataset_snapshot()
                self._append_log(f"Loaded dataset '{snap['name']}' ({snap['total']} rows)", "SUCCESS")
                return {"ok": True, "dataset": snap}
            return {"ok": False, "error": "Failed to parse dataset"}
        return {"ok": False, "cancelled": True}

    def get_macro_steps_config(self) -> Dict[str, Any]:
        return {
            "ok": True,
            "has_macro": bool(self.current_macro_path and self.events),
            "name": self.current_macro_name,
            "path": self.current_macro_path,
            "steps": self.current_macro_steps,
            "enabled_steps": list(self.enabled_steps),
            "steps_info": self._get_macro_steps_info(),
        }

    def set_macro_steps_config(self, enabled_steps: List[int]) -> Dict[str, Any]:
        if not self.events:
            return {"ok": False, "error": "Please load a .shj macro file first."}
        stages = OperationOrchestrator.split_into_stages(self.events, metadata=self.current_macro_meta)
        total = len(stages)
        valid = []
        for s in enabled_steps or []:
            try:
                num = int(s)
                if 1 <= num <= total and num not in valid:
                    valid.append(num)
            except (TypeError, ValueError):
                pass
        valid.sort()
        if not valid:
            return {"ok": False, "error": "Select at least 1 step to run."}

        self.enabled_steps = valid
        if hasattr(self.orchestrator, "switch_active_macro") and self.current_macro_path:
            self.orchestrator.switch_active_macro(
                self.current_macro_path,
                enabled_steps=list(valid),
                events=self.events,
                metadata=self.current_macro_meta,
            )
        else:
            self.orchestrator.enabled_steps = list(valid)
            self.orchestrator.total_stages = len(valid)
        if self.current_macro_path:
            norm_path = os.path.normpath(self.current_macro_path)
            self.settings_mgr.config.setdefault("macro_step_config", {})[norm_path] = valid
            self.settings_mgr.save()

        disabled = [i for i in range(1, total + 1) if i not in valid]
        if disabled:
            self._append_log(
                f"Macro step config: enabled {', '.join(str(x) for x in valid)} (disabled {', '.join(str(x) for x in disabled)})",
                "INFO",
            )
        else:
            self._append_log(f"Macro step config: all {total} step(s) enabled", "INFO")

        presets = self._serialize_presets()
        self._emit("presetsUpdated", {"presets": presets, "active_path": self.current_macro_path})

        return {
            "ok": True,
            "steps": self.current_macro_steps,
            "enabled_steps": list(self.enabled_steps),
            "steps_info": self._get_macro_steps_info(),
            "presets": presets,
        }

    def browse_gsheets_credentials(self) -> Dict[str, Any]:
        if not self._window:
            return {"ok": False}
        res = self._window.create_file_dialog(
            webview.OPEN_DIALOG,
            directory=os.getcwd(),
            file_types=("Service Account JSON (*.json)", "All files (*.*)"),
        )
        if res and len(res) > 0:
            path = res[0]
            self.settings_mgr.set("gsheets", "credentials_path", path)
            return {"ok": True, "path": path}
        return {"ok": False, "cancelled": True}

    def get_macro_steps_config(self) -> Dict[str, Any]:
        return {
            "ok": True,
            "has_macro": bool(self.current_macro_path and self.events),
            "name": self.current_macro_name,
            "path": self.current_macro_path,
            "steps": self.current_macro_steps,
            "enabled_steps": list(self.enabled_steps),
            "steps_info": self._get_macro_steps_info(),
        }

    def set_macro_steps_config(self, enabled_steps: List[int]) -> Dict[str, Any]:
        if not self.events:
            return {"ok": False, "error": "Please load a .shj macro file first."}
        stages = OperationOrchestrator.split_into_stages(self.events, metadata=self.current_macro_meta)
        total = len(stages)
        valid = []
        for s in enabled_steps or []:
            try:
                num = int(s)
                if 1 <= num <= total and num not in valid:
                    valid.append(num)
            except (TypeError, ValueError):
                pass
        valid.sort()
        if not valid:
            return {"ok": False, "error": "Select at least 1 step to run."}

        self.enabled_steps = valid
        if hasattr(self.orchestrator, "switch_active_macro") and self.current_macro_path:
            self.orchestrator.switch_active_macro(
                self.current_macro_path,
                enabled_steps=list(valid),
                events=self.events,
                metadata=self.current_macro_meta,
            )
        else:
            self.orchestrator.enabled_steps = list(valid)
            self.orchestrator.total_stages = len(valid)
        if self.current_macro_path:
            norm_path = os.path.normpath(self.current_macro_path)
            self.settings_mgr.config.setdefault("macro_step_config", {})[norm_path] = valid
            self.settings_mgr.save()

        disabled = [i for i in range(1, total + 1) if i not in valid]
        if disabled:
            self._append_log(
                f"Macro step config: enabled {', '.join(str(x) for x in valid)} (disabled {', '.join(str(x) for x in disabled)})",
                "INFO",
            )
        else:
            self._append_log(f"Macro step config: all {total} step(s) enabled", "INFO")

        presets = self._serialize_presets()
        self._emit("presetsUpdated", {"presets": presets, "active_path": self.current_macro_path})

        return {
            "ok": True,
            "steps": self.current_macro_steps,
            "enabled_steps": list(self.enabled_steps),
            "steps_info": self._get_macro_steps_info(),
            "presets": presets,
        }

    def connect_google_sheet(
        self, sheet_url: str, credentials_path: str = "", worksheet_name: str = ""
    ) -> Dict[str, Any]:
        creds = (credentials_path or self.settings_mgr.get("gsheets", "credentials_path", "")).strip()
        url = (sheet_url or self.settings_mgr.get("gsheets", "sheet_url", "")).strip()
        ws = (worksheet_name or "").strip()
        if not creds or not url:
            return {"ok": False, "error": "Please provide both Service Account JSON and Google Sheet URL."}

        ok, msg = self.player.csv_engine.load_google_sheet(url, creds, ws)
        if not ok:
            self._append_log(f"Google Sheets error: {msg}", "ERROR")
            return {"ok": False, "error": msg}

        self.settings_mgr.set("gsheets", "credentials_path", creds)
        self.settings_mgr.set("gsheets", "sheet_url", url)
        self.settings_mgr.set("gsheets", "worksheet_name", ws)
        self.settings_mgr.set("state", "last_dataset_source", "gsheets")
        self.current_dataset_path = self.player.csv_engine.filepath or ""
        self._save_dataset_snapshot()
        snap = self._get_dataset_snapshot()
        self._emit("datasetUpdated", snap)
        self._append_log(msg, "SUCCESS")
        return {"ok": True, "message": msg, "dataset": snap}

    def refresh_google_sheet(self) -> Dict[str, Any]:
        gs_cfg = self.settings_mgr.config.get("gsheets", {})
        return self.connect_google_sheet(
            gs_cfg.get("sheet_url", ""),
            gs_cfg.get("credentials_path", ""),
            gs_cfg.get("worksheet_name", ""),
        )

    def start_operation(self, params: Dict[str, Any]) -> Dict[str, Any]:
        if not self.current_macro_path:
            return {"ok": False, "error": "Please load or save a .shj macro first."}
        if getattr(self.orchestrator, "_is_running", False):
            if getattr(self.orchestrator, "is_waiting_manual_step", lambda: False)():
                self.orchestrator.resume_manual_step()
                return {"ok": True, "resumed": True}
            if getattr(self.orchestrator, "is_waiting_stage", lambda: False)():
                self.orchestrator.advance_stage()
                return {"ok": True, "resumed": True}
            return {"ok": False, "error": "Operation is already running. Click Stop first."}
        try:
            start_row = int(params.get("start_row") or 1)
            end_row = int(params.get("end_row") or 9999)
            concurrency = max(1, int(params.get("concurrency") or 1))
            speed = float(params.get("speed") or 1.0)
        except (TypeError, ValueError):
            return {"ok": False, "error": "Invalid Start, End, Profiles, or Speed value."}
        if start_row > end_row:
            return {"ok": False, "error": f"Start row ({start_row}) cannot be greater than End row ({end_row})."}
        threading.Thread(
            target=self.orchestrator.execute_operation,
            kwargs={
                "start_row": start_row,
                "end_row": end_row,
                "macro_path": self.current_macro_path,
                "target_url": str(params.get("target_url", "")),
                "fast_fill": bool(params.get("fast_fill", True)),
                "semi_automated": bool(params.get("semi_automated", True)),
                "speed": speed,
                "concurrency": concurrency,
                "profile_column": str(params.get("profile_column", "")),
                "auto_launch_profiles": bool(params.get("auto_launch_profiles", False)),
                "enabled_steps": list(self.enabled_steps) if self.enabled_steps else None,
            },
            daemon=True,
        ).start()
        return {"ok": True}

    def stop_operation(self) -> Dict[str, Any]:
        self.orchestrator.stop()
        return {"ok": True}

    def mark_rows_done(self, row_numbers: List[int]) -> Dict[str, Any]:
        eng = getattr(self.player, "csv_engine", None)
        if not eng:
            return {"ok": False, "error": "No dataset loaded."}
        is_csv = hasattr(eng, "rows")
        total = eng.get_row_count() if hasattr(eng, "get_row_count") else 0
        if total < 1:
            return {"ok": False, "error": "Dataset is empty."}

        marked: List[int] = []
        seen = set()
        for r in row_numbers or []:
            try:
                display_row = int(r)
            except (TypeError, ValueError):
                continue
            if display_row in seen:
                continue
            seen.add(display_row)
            internal_idx = (display_row - 1) if is_csv else display_row
            if is_csv and not (0 <= internal_idx < total):
                continue
            if not is_csv and not (2 <= internal_idx <= total):
                continue
            try:
                eng.mark_row_status(internal_idx, "Status", "Complete")
                marked.append(display_row)
            except Exception:
                pass

        if not marked:
            return {"ok": False, "error": "No valid rows selected."}

        self._save_dataset_snapshot()
        snap = self._get_dataset_snapshot()
        self._emit("datasetUpdated", snap)
        self._append_log(
            f"Marked {len(marked)} row(s) as Complete: {', '.join(str(x) for x in sorted(marked)[:10])}"
            + ("..." if len(marked) > 10 else ""),
            "SUCCESS",
        )
        return {"ok": True, "marked": sorted(marked), "dataset": snap}

    def resume_manual_step(self) -> Dict[str, Any]:
        if getattr(self.orchestrator, "is_waiting_stage", lambda: False)():
            self.orchestrator.advance_stage()
        else:
            self.orchestrator.resume_manual_step()
        return {"ok": True}

    def save_ai_settings(self, api_key: str, model: str) -> Dict[str, Any]:
        if api_key:
            self.settings_mgr.set("ai", "api_key", api_key.strip())
            self.ai_client.api_key = api_key.strip()
        if model:
            self.settings_mgr.set("ai", "model", model.strip())
        self._append_log("AI Co-Pilot settings saved", "SUCCESS")
        return {"ok": True}

    # --- Auto-Updater API ---
    def _on_update_check_result(self, update_info: Optional[Dict[str, Any]]):
        if not update_info:
            return
        self.pending_update = update_info
        ver = update_info.get("version", "")
        self._append_log(f"Remote Update Available: v{ver}", "WARN")
        self._emit("updateAvailable", update_info)

    def check_for_updates(self) -> Dict[str, Any]:
        try:
            info = UpdateChecker.check_for_updates_sync()
            if info:
                self._on_update_check_result(info)
                return {"ok": True, "update": info, "current_version": __version__}
            return {"ok": True, "update": None, "current_version": __version__}
        except Exception as e:
            return {"ok": False, "error": str(e), "current_version": __version__}

    def start_auto_update(self) -> Dict[str, Any]:
        if not self.pending_update:
            return {"ok": False, "error": "No pending update available."}
        if self._update_downloading:
            return {"ok": False, "error": "Update download is already in progress."}

        download_url = self.pending_update.get("download_url", "")
        html_url = self.pending_update.get("html_url", "https://github.com/ypolash/shohojmacro/releases")
        ver = self.pending_update.get("version", "")
        if not download_url:
            return {"ok": False, "error": "Missing release download URL."}

        self._update_downloading = True
        cancel_event = threading.Event()
        self._update_cancel_event = cancel_event

        def worker():
            last_emit = [0.0]

            def on_progress(downloaded: int, total: int, speed: float):
                if cancel_event.is_set():
                    return
                now = time.time()
                if now - last_emit[0] < 0.15 and downloaded < total:
                    return
                last_emit[0] = now
                percent = (downloaded / total * 100.0) if total > 0 else 0.0
                self._emit("updateProgress", {
                    "downloaded": downloaded,
                    "total": total,
                    "speed": speed,
                    "percent": round(percent, 1),
                })

            try:
                zip_path = UpdateChecker.download_update_package(
                    download_url,
                    progress_callback=on_progress,
                    cancel_event=cancel_event,
                )
                if cancel_event.is_set():
                    return
                self._emit("updateComplete", {"version": ver})
                time.sleep(0.8)
                UpdateChecker.launch_updater_batch(zip_path)
            except Exception as e:
                self._update_downloading = False
                self._emit("updateError", {
                    "error": str(e),
                    "cancelled": cancel_event.is_set(),
                    "html_url": html_url,
                })

        threading.Thread(target=worker, daemon=True).start()
        return {"ok": True}

    def cancel_auto_update(self) -> Dict[str, Any]:
        if self._update_cancel_event:
            self._update_cancel_event.set()
        self._update_downloading = False
        return {"ok": True}

    def open_release_page(self, url: str = "") -> Dict[str, Any]:
        target = url or (self.pending_update or {}).get("html_url") or "https://github.com/ypolash/shohojmacro/releases"
        webbrowser.open(target)
        return {"ok": True}


def run_web_studio():
    init_dpi_awareness()
    api = WebBridgeAPI(start_services=True)
    web_dir = _resolve_web_dir()
    index_path = os.path.join(web_dir, "index.html")

    window = webview.create_window(
        title=f"{__app_name__} v{__version__} • Studio",
        url=index_path,
        js_api=api,
        width=1320,
        height=820,
        min_size=(1040, 680),
        maximized=True,
        background_color="#ECEEF2",
    )
    api.attach_window(window)
    window.events.closed += api.shutdown
    webview.start(debug=False)
