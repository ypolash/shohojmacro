import time
import threading
import concurrent.futures
import copy
import os
import re
from typing import Callable, Optional
from shohoj_macro.core.excel_engine import ExcelDataEngine
from shohoj_macro.core.csv_engine import CSVDataEngine
from shohoj_macro.core.proxy_manager import ProxySessionManager
from shohoj_macro.core.nst_controller import NSTController
from shohoj_macro.core.cdp_spatial_bridge import CDPSpatialBridge
from shohoj_macro.core.player import MacroPlayer
from shohoj_macro.core.events import MacroEvent, EventType
from shohoj_macro.core.country_mapper import CountryMapper
from shohoj_macro.core.name_splitter import NameSplitter
from shohoj_macro.ai.openrouter_client import OpenRouterClient
from shohoj_macro.ai.captcha_solver import ReCaptchaSolver
from shohoj_macro.core.storage import MacroStorage
from shohoj_macro.core.settings_manager import SettingsManager
from shohoj_macro.utils.win32_input import (
    get_foreground_window_handle,
    get_foreground_window_title,
    focus_window_robust,
    send_key_down,
    send_key_up,
    send_key_press,
    send_smart_text,
)

try:
    import winsound
except ImportError:
    winsound = None


class OperationOrchestrator:
    """
    Master controller that executes multi-phase operations.
    Supports semi-automated form-filling, manual step pause/resume,
    custom confirmation word tagging ('Polash'), and dynamic row completion actions.
    """

    def __init__(self,
                 excel_engine: ExcelDataEngine,
                 proxy_manager: ProxySessionManager,
                 nst_controller: NSTController,
                 macro_player: MacroPlayer,
                 ai_client: OpenRouterClient,
                 captcha_solver: ReCaptchaSolver,
                 cdp_bridge: CDPSpatialBridge):

        self.excel = excel_engine
        self.proxy_manager = proxy_manager
        self.nst = nst_controller
        self.player = macro_player
        self.ai = ai_client
        self.captcha = captcha_solver
        self.cdp = cdp_bridge

        self._stop_requested = False
        self._manual_resume_event = threading.Event()
        self._is_waiting_manual = False
        # Stage-by-stage execution ([Step 1], [Step 2], ... tags in event comments)
        self._stage_event = threading.Event()
        self._is_waiting_stage = False
        self.current_stage = 0
        self.total_stages = 0
        self.enabled_steps: Optional[list[int]] = None
        self._macro_lock = threading.Lock()
        self._active_macro_path: str = ""
        self._live_template_events: Optional[list] = None
        self._live_template_meta: Optional[dict] = None
        self._macro_version: int = 0
        self.active_batch_range: Optional[tuple] = None
        self._active_batch_players: list = []
        self.active_row_profiles: dict[int, str] = {}
        self._is_running: bool = False
        self._worker_thread: Optional[threading.Thread] = None
        self._current_conf_word = "Complete"
        self._current_action = "➡️ Move to Next Row"
        self.app_hwnd: Optional[int] = None
        self._target_hwnd: Optional[int] = None

        self.on_log: Optional[Callable[[str], None]] = None
        self.on_supervised_intercept: Optional[Callable[[MacroEvent, Callable[[bool], None]], None]] = None
        self.on_waiting_manual_step: Optional[Callable[[int], None]] = None
        self.on_execution_state_change: Optional[Callable[[str, int, int], None]] = None

    def log(self, msg: str, level: str = "INFO"):
        if self.on_log:
            try:
                self.on_log(msg)
            except Exception:
                pass
        else:
            try:
                print(f"[{level}] [Orchestrator] {msg}")
            except UnicodeEncodeError:
                safe_msg = msg.encode("ascii", "replace").decode("ascii")
                print(f"[{level}] [Orchestrator] {safe_msg}")

    def _notify_state(self, state: str, curr_row: int = 0, end_row: int = 0):
        if self.on_execution_state_change:
            try:
                self.on_execution_state_change(state, curr_row, end_row)
            except Exception:
                pass

    def switch_active_macro(
        self,
        macro_path: str,
        enabled_steps: Optional[list[int]] = None,
        events: Optional[list] = None,
        metadata: Optional[dict] = None,
    ) -> bool:
        """Hot-swaps the active .shj preset in a thread-safe way (works even while running)."""
        if events is None or metadata is None:
            if not macro_path or not os.path.exists(macro_path):
                self.log(f"Preset switch failed: file not found ({macro_path})", "ERROR")
                return False
            loaded_events, loaded_meta = MacroStorage.load_macro_from_file(macro_path)
            if events is None:
                events = loaded_events
            if metadata is None:
                metadata = loaded_meta

        raw_stages = self.split_into_stages(events, metadata=metadata)
        valid_enabled = None
        if enabled_steps is not None:
            valid_enabled = [int(s) for s in enabled_steps if 1 <= int(s) <= max(1, len(raw_stages))]
            valid_enabled = sorted(set(valid_enabled)) or None

        with self._macro_lock:
            self._active_macro_path = macro_path or ""
            self._live_template_events = copy.deepcopy(list(events))
            self._live_template_meta = copy.deepcopy(metadata or {})
            self.enabled_steps = list(valid_enabled) if valid_enabled else None
            self._macro_version += 1
            active_pairs = self.filter_enabled_stages(raw_stages, self.enabled_steps)
            self.total_stages = len(active_pairs)
            ver = self._macro_version

        preset_name = (metadata or {}).get("name") or (os.path.splitext(os.path.basename(macro_path))[0] if macro_path else "Preset")
        if self._is_running:
            self.log(
                f"🔄 Live preset switched to '{preset_name}' (v{ver}, {len(events)} actions) — will apply to running work.",
                "SUCCESS",
            )
        return True

    def _get_active_macro_snapshot(self, fallback_events: list, fallback_meta: Optional[dict] = None):
        """Returns (events, metadata, enabled_steps, version) atomically."""
        with self._macro_lock:
            evs = self._live_template_events if self._live_template_events is not None else fallback_events
            meta = self._live_template_meta if self._live_template_meta is not None else (fallback_meta or {})
            en = list(self.enabled_steps) if self.enabled_steps is not None else None
            ver = self._macro_version
        return list(evs), dict(meta), en, ver

    def _interpolate_events_for_row(self, template_events: list, internal_idx: int) -> list:
        """Deep-copies template events and interpolates {{variable}} placeholders for a row."""
        r_events = copy.deepcopy(template_events)
        for ev in r_events:
            raw_val = ev.text or ev.target_value or ""
            if "{{" in raw_val:
                interp = self.excel.interpolate_text(raw_val, internal_idx)
                ev.text = interp
                ev.target_value = interp
            elif raw_val:
                ev.text = raw_val
                ev.target_value = raw_val
        return r_events

    def is_waiting_manual_step(self) -> bool:
        """Returns True if the orchestrator is currently waiting for user verification."""
        return self._is_waiting_manual

    def is_waiting_stage(self) -> bool:
        """Returns True if a stage finished and the engine is waiting for 'Next Step'."""
        return self._is_waiting_stage

    def advance_stage(self):
        """Called by GUI 'Next Step' to run the next stage of the current row or batch."""
        if hasattr(self.cdp, 'clear_target_cache'):
            self.cdp.clear_target_cache()
        if hasattr(self, '_active_batch_players'):
            for p in self._active_batch_players:
                if hasattr(p, 'cdp_bridge') and hasattr(p.cdp_bridge, 'clear_target_cache'):
                    p.cdp_bridge.clear_target_cache()
        self._is_waiting_stage = False
        self._stage_event.set()

    _STAGE_TAG = re.compile(r"^\s*\[\s*step\s*(\d+)\s*\]", re.IGNORECASE)
    _COMPLETED_STATUSES = {"COMPLETE", "COMPLETED", "POLASH", "DONE", "CONFIRMED", "SUCCESS", "REGISTERED"}

    @classmethod
    def _get_completed_status(cls, raw_data: dict) -> str:
        """Returns the status string if the row's Status is already completed, else ''."""
        if not raw_data:
            return ""
        for k, v in raw_data.items():
            if k and str(k).strip().lower() in ("status", "_macro_status"):
                val = str(v or "").strip()
                if val.upper() in cls._COMPLETED_STATUSES:
                    return val
        return ""

    @classmethod
    def split_into_stages(cls, events: list, metadata: dict = None) -> list:
        """
        Splits events into stages using '[Step N]' tags at the start of event comments.
        If metadata explicitly configures 1 step ('steps'/'step_count'/'stages' == 1),
        all events are kept in a single stage.
        Untagged events stay in the current stage. A new stage starts whenever the
        step number changes. No tags at all -> one stage containing every event.
        """
        if isinstance(metadata, dict):
            for key in ("steps", "step_count", "stages"):
                val = metadata.get(key)
                if val is not None:
                    try:
                        if int(val) == 1:
                            return [list(events)]
                        break
                    except (TypeError, ValueError):
                        pass

        stages = []
        current = []
        current_no = None
        for ev in events:
            m = cls._STAGE_TAG.match(getattr(ev, "comment", "") or "")
            if m:
                no = int(m.group(1))
                if current_no is not None and no != current_no and current:
                    stages.append(current)
                    current = []
                current_no = no
            current.append(ev)
        if current:
            stages.append(current)
        return stages or [list(events)]

    @staticmethod
    def filter_enabled_stages(stages: list, enabled_steps=None) -> list:
        """Filter stages to only the 1-based step indices in enabled_steps (or all if None/empty)."""
        if not enabled_steps:
            return [(idx, stg) for idx, stg in enumerate(stages, start=1)]
        enabled_set = set()
        for s in enabled_steps:
            try:
                enabled_set.add(int(s))
            except (TypeError, ValueError):
                pass
        if not enabled_set:
            return [(idx, stg) for idx, stg in enumerate(stages, start=1)]
        filtered = [(idx, stg) for idx, stg in enumerate(stages, start=1) if idx in enabled_set]
        return filtered or [(idx, stg) for idx, stg in enumerate(stages, start=1)]

    def set_target_hwnd(self, hwnd: int):
        """Explicitly sets the target window handle to refocus before actions."""
        if hwnd:
            self._target_hwnd = hwnd

    def _refocus_target_window(self):
        """Ensures the target application or browser window is restored to foreground."""
        if getattr(self.cdp, '_connected', False) and hasattr(self.cdp, 'bring_to_front'):
            try:
                self.cdp.bring_to_front()
            except Exception:
                pass

        if self._target_hwnd and (not self.app_hwnd or self._target_hwnd != self.app_hwnd):
            try:
                focus_window_robust(self._target_hwnd)
            except Exception:
                pass

    def _navigate_active_browser(self, url: str):
        """Navigates active browser window to URL by focusing address bar (Ctrl+L)."""
        if not url:
            return
        try:
            self._refocus_target_window()
            time.sleep(0.2)
            VK_CONTROL = 0x11
            VK_L = 0x4C
            VK_RETURN = 0x0D
            send_key_down(VK_CONTROL)
            send_key_press(VK_L, hold_ms=35)
            send_key_up(VK_CONTROL)
            time.sleep(0.2)
            send_smart_text(url, wpm=160, auto_clear_first=False)
            time.sleep(0.1)
            send_key_press(VK_RETURN, hold_ms=45)
            time.sleep(1.5)
        except Exception as e:
            self.log(f"Active browser navigation warning: {e}", "WARNING")

    def resume_manual_step(self, conf_word: str = "Complete", action: str = "➡️ Move to Next Row", target_hwnd: Optional[int] = None):
        """Called by GUI or Floating HUD when the user completes manual interaction."""
        if hasattr(self.cdp, 'clear_target_cache'):
            self.cdp.clear_target_cache()
        if hasattr(self, '_active_batch_players'):
            for p in self._active_batch_players:
                if hasattr(p, 'cdp_bridge') and hasattr(p.cdp_bridge, 'clear_target_cache'):
                    p.cdp_bridge.clear_target_cache()
        if target_hwnd:
            self._target_hwnd = target_hwnd
        if conf_word:
            self._current_conf_word = conf_word
        if action:
            self._current_action = action

        self._is_waiting_manual = False
        self._manual_resume_event.set()

    def stop(self):
        """Terminates active operations and clears wait conditions to prevent deadlocks."""
        self._stop_requested = True
        self._is_waiting_manual = False
        self._is_waiting_stage = False
        self._manual_resume_event.set()  # Unblock thread if paused
        self._stage_event.set()
        self.player.stop()
        self.active_batch_range = None
        if hasattr(self, '_active_batch_players'):
            for p in self._active_batch_players:
                try:
                    p.stop()
                except Exception:
                    pass
        self._notify_state("STOPPED")

    def execute_operation(self,
                          start_row: int = 1,
                          end_row: int = 9999,
                          macro_path: str = "",
                          target_url: str = "",
                          test_run: bool = False,
                          supervised: bool = False,
                          auto_launch_profiles: bool = False,
                          semi_automated: bool = True,
                          confirmation_word: str = "Complete",
                          completion_action: str = "➡️ Move to Next Row",
                          profile_column: str = "",
                          fast_fill: bool = True,
                          speed: float = 1.0,
                          concurrency: int = 1,
                          enabled_steps: Optional[list[int]] = None):
        """Execute operation across dataset rows in a background worker thread."""
        if self._is_running:
            self.stop()
            if self._worker_thread and self._worker_thread.is_alive():
                self._worker_thread.join(timeout=2.0)

        self._stop_requested = False
        self.active_row_profiles.clear()
        self._manual_resume_event.clear()
        self._is_waiting_manual = False
        self._stage_event.clear()
        self._is_waiting_stage = False
        self._current_conf_word = confirmation_word or "Complete"
        self._current_action = completion_action or "➡️ Move to Next Row"

        self.player.supervised_mode = supervised
        self.player.on_supervised_intercept = self._handle_intercept
        self.player.fast_fill_mode = fast_fill
        self.auto_launch_profiles = auto_launch_profiles
        if enabled_steps is not None:
            self.enabled_steps = list(enabled_steps) if enabled_steps else None

        if not macro_path:
            self.log("Error: No macro file selected.", "ERROR")
            self._notify_state("IDLE")
            return

        total_rows = self.excel.get_row_count()
        if total_rows < 1:
            self.log("No data rows found in dataset to process.", "WARNING")
            self._notify_state("IDLE")
            return

        is_csv = isinstance(self.excel, CSVDataEngine) or hasattr(self.excel, 'rows')

        # Normalize row bounds
        if is_csv:
            start_row = max(1, start_row)
            if start_row > total_rows:
                self.log(f"Start row {start_row} exceeds total dataset rows ({total_rows}).", "ERROR")
                self._notify_state("IDLE")
                return
            end_row = min(end_row, total_rows)
        else:
            start_row = max(2, start_row)
            if start_row > total_rows:
                self.log(f"Start row {start_row} exceeds total Excel rows ({total_rows}).", "ERROR")
                self._notify_state("IDLE")
                return
            end_row = min(end_row, total_rows)

        if test_run:
            end_row = start_row
            concurrency = 1

        self._is_running = True
        self._notify_state("RUNNING", start_row, end_row)

        def _guarded_run():
            try:
                self._run_loop(start_row, end_row, macro_path, target_url, semi_automated, is_csv, profile_column, fast_fill, speed, concurrency)
            finally:
                self._is_running = False
                self.active_row_profiles.clear()

        thread = threading.Thread(
            target=_guarded_run,
            daemon=True
        )
        self._worker_thread = thread
        thread.start()

    def _handle_intercept(self, event, resume_callback):
        if self.on_supervised_intercept:
            self.on_supervised_intercept(event, resume_callback)
        else:
            resume_callback(True)

    def _run_batch_loop(self, start_row: int, end_row: int, concurrency: int,
                        template_events: list, target_url: str,
                        semi_automated: bool, is_csv: bool, profile_column: str = "",
                        fast_fill: bool = True, speed: float = 1.0,
                        template_meta: dict = None):
        """
        Executes operation concurrently across multiple NSTBrowser profiles in synchronized batches.
        All profiles in the batch advance through steps together (Step 1 -> Step 2 -> Step 3).
        """
        self.log(f"🚀 Starting Multi-Profile Batch Operation: Rows {start_row} to {end_row} (Batch Size: {concurrency}, Speed: {speed:.1f}x, Semi-Auto: {semi_automated})", "SUCCESS")

        curr_row = start_row
        while curr_row <= end_row:
            if self._stop_requested:
                self.log("Operation stopped by user.")
                break

            batch_end = min(curr_row + concurrency - 1, end_row)
            batch_rows = list(range(curr_row, batch_end + 1))
            batch_label = f"Rows {batch_rows[0]}-{batch_rows[-1]}" if len(batch_rows) > 1 else f"Row {batch_rows[0]}"
            self.active_batch_range = (batch_rows[0], batch_rows[-1])

            self.current_stage = 0
            self._notify_state("RUNNING", batch_rows[0], end_row)
            self.log(f"--- 🔄 Processing Batch {batch_label} ({len(batch_rows)} profiles) ---")

            # Refresh active preset snapshot for each batch (supports live switching)
            cur_tpl_events, cur_tpl_meta, cur_enabled_steps, batch_macro_ver = self._get_active_macro_snapshot(
                template_events, template_meta
            )
            template_events = cur_tpl_events
            template_meta = cur_tpl_meta

            # 1. Collect Row Data
            batch_rows_info = []
            for r in batch_rows:
                internal_idx = (r - 1) if is_csv else r
                raw_data = self.excel.get_row_data(internal_idx)
                non_empty = [v for k, v in raw_data.items() if v and not str(k).startswith('_')]
                if not raw_data or not non_empty:
                    self.log(f"Row {r} is empty. Skipping.")
                    continue
                done_status = self._get_completed_status(raw_data)
                if done_status:
                    self.log(f"⏭️ Row {r} already has Status '{done_status}'. Skipping.", "INFO")
                    continue

                sm = SettingsManager()
                target_col = profile_column or sm.get("nst", "profile_column", "")
                email = ""
                if target_col and raw_data.get(target_col):
                    email = str(raw_data.get(target_col)).strip()
                else:
                    for key in ["Email", "email", "EMAIL", "Username", "username", "Profile", "profile"]:
                        if raw_data.get(key):
                            email = str(raw_data.get(key)).strip()
                            break

                first_name = str(raw_data.get("First Name", "") or raw_data.get("first_name", "") or "").strip()
                last_name = str(raw_data.get("Last Name", "") or raw_data.get("last_name", "") or "").strip()
                profile_name = str(raw_data.get("Profile", "") or raw_data.get("profile", "") or "").strip()

                batch_rows_info.append({
                    "row": r,
                    "internal_idx": internal_idx,
                    "raw_data": raw_data,
                    "email": email,
                    "profile": profile_name,
                    "first_name": first_name,
                    "last_name": last_name
                })

            if not batch_rows_info:
                curr_row = batch_end + 1
                continue

            for r_info in batch_rows_info:
                self.excel.mark_row_status(r_info["internal_idx"], "Status", "IN PROGRESS")

            # 2. Browser Discovery & Mapping
            self.log(f"Scanning open NSTBrowser instances to bind {len(batch_rows_info)} profiles...")
            running_browsers = self.nst.get_all_running_browsers()
            matched_map = self.nst.match_browsers_to_rows(batch_rows_info, running_browsers)

            # Optional Auto-Launch for unassigned rows
            if getattr(self, 'auto_launch_profiles', False):
                for r_info in batch_rows_info:
                    r = r_info["row"]
                    if r not in matched_map:
                        p_ident = r_info["profile"] or r_info["email"] or f"user_{r}"
                        self.log(f"Auto-launching NST profile '{p_ident}' for Row {r}...")
                        try:
                            ws_url = self.nst.prepare_and_launch(p_ident)
                            if ws_url:
                                matched_map[r] = {"port": 0, "ws_url": ws_url}
                        except Exception as l_err:
                            self.log(f"Failed to auto-launch profile for Row {r}: {l_err}", "WARNING")

            # 3. Initialize Workers
            workers = []
            for r_info in batch_rows_info:
                r = r_info["row"]
                b_info = matched_map.get(r)
                if not b_info or not b_info.get("ws_url"):
                    self.log(f"⚠️ No browser profile matched for Row {r}! Skipping this row.", "ERROR")
                    self.excel.mark_row_status(r_info["internal_idx"], "Status", "❌ NO BROWSER")
                    continue

                ws_url = b_info.get("ws_url")
                port_label = f"port {b_info.get('port')}" if b_info.get('port') else ws_url
                ident_str = f"'{r_info['email']}'" if r_info['email'] else f"Row {r}"
                self.log(f"🔗 Row {r} ({ident_str}) -> Bound to browser on {port_label}", "SUCCESS")

                w_cdp = CDPSpatialBridge()
                w_cdp.connect(ws_url)

                w_player = MacroPlayer(
                    on_log_message=lambda msg, lvl="INFO", row_num=r: self.log(f"[Row {row_num}] {msg}", lvl)
                )
                w_player.cdp_bridge = w_cdp
                w_player.fast_fill_mode = fast_fill
                # Use safe clone instead of deepcopy - avoids pickling Tkinter GUI callbacks
                if hasattr(self.excel, 'clone_for_worker'):
                    w_player.csv_engine = self.excel.clone_for_worker(r_info["internal_idx"])
                else:
                    w_player.csv_engine = copy.deepcopy(self.excel)
                    w_player.csv_engine.current_row_idx = r_info["internal_idx"]

                # Interpolate macro events for this row
                r_events = self._interpolate_events_for_row(template_events, r_info["internal_idx"])

                raw_stages = self.split_into_stages(r_events, metadata=template_meta)
                filtered_pairs = self.filter_enabled_stages(raw_stages, cur_enabled_steps)
                r_stages = [stg for _, stg in filtered_pairs]
                r_stage_nos = [orig_no for orig_no, _ in filtered_pairs]

                workers.append({
                    "row": r,
                    "internal_idx": r_info["internal_idx"],
                    "cdp": w_cdp,
                    "player": w_player,
                    "events": r_events,
                    "stages": r_stages,
                    "stage_numbers": r_stage_nos,
                    "ws_url": ws_url
                })
                self.active_row_profiles[r] = f"Profile {len(workers)}"

            if not workers:
                self.log(f"❌ Batch {batch_label} aborted: No browser profiles available.", "ERROR")
                curr_row = batch_end + 1
                continue

            self._active_batch_players = [w["player"] for w in workers]
            self._notify_state("RUNNING", batch_rows[0], end_row)
            total_stages = max(len(w["stages"]) for w in workers)
            self.total_stages = total_stages

            # 4. Synchronized Stage Execution across Workers
            for stage_idx in range(total_stages):
                if self._stop_requested:
                    break

                stage_no = stage_idx + 1
                self.current_stage = stage_no
                for w in workers:
                    if hasattr(w["cdp"], 'clear_target_cache'):
                        w["cdp"].clear_target_cache()

                self._notify_state("RUNNING", batch_rows[0], end_row)
                self.log(f"⚡ [Batch {batch_label}] Executing Step {stage_no} of {total_stages} simultaneously across {len(workers)} profiles (Speed: {speed:.1f}x)...")

                def _exec_worker_stage(w):
                    if stage_idx >= len(w["stages"]):
                        return True
                    stg_events = w["stages"][stage_idx]
                    orig_step_no = (w.get("stage_numbers") or [])[stage_idx] if stage_idx < len(w.get("stage_numbers") or []) else stage_no
                    # Step 1 auto-navigation guard
                    if orig_step_no == 1 and hasattr(w["cdp"], 'get_active_url'):
                        try:
                            cur_url = (w["cdp"].get_active_url() or "").lower()
                            if any(k in cur_url for k in ["checkout", "confirmation", "complete", "b2c_1a_signinticketpro"]):
                                default_ballot_url = "https://tickets.cricketworldcup.com/event/ballot-registration-all-fixtures-f7dyds"
                                w["cdp"].navigate(target_url or default_ballot_url)
                                time.sleep(1.5)
                        except Exception:
                            pass
                    w["player"].load_events(stg_events)
                    w["player"].play(loops=1, speed=speed, auto_csv_loops=False, fast_fill_mode=fast_fill)
                    while w["player"].is_playing() and not self._stop_requested:
                        time.sleep(0.05)
                    return not (w["player"]._stop_requested or getattr(w["player"], 'had_step_error', False))

                with concurrent.futures.ThreadPoolExecutor(max_workers=len(workers)) as pool:
                    futures = {pool.submit(_exec_worker_stage, w): w for w in workers}
                    for fut in concurrent.futures.as_completed(futures):
                        w = futures[fut]
                        try:
                            ok = fut.result()
                            if not ok:
                                self.log(f"⚠️ Row {w['row']} encountered an issue during Step {stage_no}.", "WARNING")
                        except Exception as stg_err:
                            self.log(f"⚠️ Row {w['row']} error during Step {stage_no}: {stg_err}", "ERROR")

                if self._stop_requested:
                    break

                # Stage Pause Gate
                if semi_automated and stage_no < total_stages:
                    self._is_waiting_stage = True
                    self._stage_event.clear()
                    self._notify_state("WAITING_STAGE", batch_rows[0], end_row)
                    if winsound:
                        try:
                            winsound.MessageBeep(winsound.MB_ICONASTERISK)
                        except Exception:
                            pass

                    if stage_no == 1:
                        self.log(f"✅ [Batch {batch_label}] Step 1 (Ballot fixtures) completed across all profiles! Click '⏩ Next Step' (or F9) to run Step 2 (Sign Up).")
                    elif stage_no == 2:
                        self.log(f"✅ [Batch {batch_label}] Step 2 (Sign Up) completed across all profiles! Verify email codes/OTPs in browser windows, then click '⏩ Next Step' (or F9) to run Step 3 (Checkout).")
                    else:
                        self.log(f"✅ [Batch {batch_label}] Step {stage_no} done. Click '⏩ Next Step' (or F9) to proceed.")

                    while not self._stage_event.is_set() and not self._stop_requested:
                        self._stage_event.wait(timeout=0.2)

                    self._is_waiting_stage = False
                    if self._stop_requested:
                        break

                    # If user switched preset while paused at stage gate, rebuild worker stages live
                    new_tpl_ev, new_tpl_meta, new_en, new_ver = self._get_active_macro_snapshot(
                        template_events, template_meta
                    )
                    if new_ver != batch_macro_ver:
                        batch_macro_ver = new_ver
                        template_events = new_tpl_ev
                        template_meta = new_tpl_meta
                        cur_enabled_steps = new_en
                        for w in workers:
                            w_ev = self._interpolate_events_for_row(template_events, w["internal_idx"])
                            w_raw = self.split_into_stages(w_ev, metadata=template_meta)
                            w_filtered = self.filter_enabled_stages(w_raw, cur_enabled_steps)
                            w["events"] = w_ev
                            w["stages"] = [stg for _, stg in w_filtered]
                            w["stage_numbers"] = [orig_no for orig_no, _ in w_filtered]
                        total_stages = max((len(w["stages"]) for w in workers), default=0)
                        self.total_stages = total_stages
                        self.log(f"🔄 Batch {batch_label} switched to new preset mid-run ({total_stages} stage(s)).", "SUCCESS")

            if self._stop_requested:
                self.log("Operation stopped by user.")
                break

            # 5. Form Integrity Guard across all workers
            for w in workers:
                if hasattr(w["player"], 'verify_and_repair_form'):
                    try:
                        last_stage = w["stages"][-1] if w["stages"] else w["events"]
                        repaired = w["player"].verify_and_repair_form(last_stage, w["internal_idx"])
                        if repaired:
                            self.log(f"🛡️ [Row {w['row']}] Auto-healed: {', '.join(repaired)}", "SUCCESS")
                    except Exception:
                        pass

            # 6. Manual Check Gate
            if semi_automated:
                self._is_waiting_manual = True
                self._manual_resume_event.clear()
                self._notify_state("WAITING_MANUAL", batch_rows[0], end_row)
                if winsound:
                    try:
                        winsound.MessageBeep(winsound.MB_ICONASTERISK)
                    except Exception:
                        pass
                self.log(f"🔔 [Batch {batch_label}] Rows {batch_label} filled! Waiting for manual check (QR / Checkbox / Reserve)... Click 'Done' (or hit F9) to confirm and continue.")

                while not self._manual_resume_event.is_set() and not self._stop_requested:
                    self._manual_resume_event.wait(timeout=0.2)

                self._is_waiting_manual = False

            if self._stop_requested:
                self.log("Operation stopped by user.")
                break

            # 7. Mark Completed
            for w in workers:
                self.active_row_profiles.pop(w["row"], None)
                self.excel.mark_row_status(w["internal_idx"], "Status", self._current_conf_word)
            self.log(f"🎉 [Batch {batch_label}] All {len(workers)} rows successfully marked as '{self._current_conf_word}'!")

            self._active_batch_players = []
            curr_row = batch_end + 1

        self._active_batch_players = []
        self.active_row_profiles.clear()
        self.active_batch_range = None
        if self._stop_requested:
            self._notify_state("STOPPED")
            self.log("Operation stopped by user.")
        else:
            self._notify_state("FINISHED", min(curr_row - 1, end_row), end_row)
            self.log(f"🏁 Multi-Profile Batch Operation completed.")

    def _run_loop(self, start_row: int, end_row: int, macro_path: str, target_url: str,
                  semi_automated: bool, is_csv: bool, profile_column: str = "",
                  fast_fill: bool = True, speed: float = 1.0, concurrency: int = 1):
        if concurrency > 1:
            try:
                template_events, template_meta = MacroStorage.load_macro_from_file(macro_path)
                with self._macro_lock:
                    self._active_macro_path = macro_path
                    self._live_template_events = copy.deepcopy(list(template_events))
                    self._live_template_meta = copy.deepcopy(template_meta or {})
                self.total_stages = MacroStorage.detect_macro_steps(template_events, template_meta)
            except Exception as e:
                self.log(f"Failed to load macro: {e}", "ERROR")
                self._notify_state("IDLE")
                return
            return self._run_batch_loop(
                start_row=start_row,
                end_row=end_row,
                concurrency=concurrency,
                template_events=template_events,
                target_url=target_url,
                semi_automated=semi_automated,
                is_csv=is_csv,
                profile_column=profile_column,
                fast_fill=fast_fill,
                speed=speed,
                template_meta=template_meta,
            )

        self.log(f"Starting Operation from Row {start_row} to {end_row} (Fast-Fill: {fast_fill}, Speed: {speed:.1f}x, Semi-Auto: {semi_automated})")

        try:
            template_events, template_meta = MacroStorage.load_macro_from_file(macro_path)
            with self._macro_lock:
                self._active_macro_path = macro_path
                self._live_template_events = copy.deepcopy(list(template_events))
                self._live_template_meta = copy.deepcopy(template_meta or {})
            self.total_stages = MacroStorage.detect_macro_steps(template_events, template_meta)
            self.log(f"Loaded {len(template_events)} events ({self.total_stages} step{'s' if self.total_stages > 1 else ''}) from macro template.")
        except Exception as e:
            self.log(f"Failed to load macro: {e}", "ERROR")
            self._notify_state("IDLE")
            return

        # Pre-Flight: Check if CDP actions exist in this macro template
        needs_cdp = any(ev.event_type in (EventType.CDP_PHYSICAL_INPUT, EventType.AI_CAPTCHA_SOLVE) for ev in template_events)
        if needs_cdp and not getattr(self, 'auto_launch_profiles', False):
            is_alive = False
            if getattr(self.cdp, '_connected', False) and hasattr(self.cdp, 'is_alive'):
                is_alive = self.cdp.is_alive()

            if not is_alive:
                self.log("Macro requires browser DOM/CDP actions. Probing for running browser...")
                ws_url = self.nst.find_running_browser_ws_url()
                if ws_url:
                    self.cdp.connect(ws_url)
                    is_alive = hasattr(self.cdp, 'is_alive') and self.cdp.is_alive()

            if not is_alive:
                self.log("❌ Execution Aborted: Macro contains CDP web element actions, but no browser is connected or listening on a debugging port.", "ERROR")
                self.log("💡 Tip: Launch Chrome with '--remote-debugging-port=9222' or enable 'Auto-Launch NST Profiles'.", "INFO")
                self._notify_state("IDLE")
                return

        curr_row = start_row

        while curr_row <= end_row:
            if self._stop_requested:
                self.log("Operation stopped by user.")
                break

            if hasattr(self.cdp, 'clear_target_cache'):
                self.cdp.clear_target_cache()

            internal_idx = (curr_row - 1) if is_csv else curr_row
            display_row = curr_row
            self.current_stage = 0

            self._notify_state("RUNNING", display_row, end_row)
            self.log(f"--- Processing Row {display_row} ---")

            try:
                # PHASE 1: Data Load
                raw_data = self.excel.get_row_data(internal_idx)
                non_empty = [v for k, v in raw_data.items() if v and not str(k).startswith('_')]
                if not raw_data or not non_empty:
                    self.log(f"Row {display_row} is empty. Skipping.")
                    curr_row += 1
                    continue
                done_status = self._get_completed_status(raw_data)
                if done_status:
                    self.log(f"⏭️ Row {display_row} already has Status '{done_status}'. Skipping.", "INFO")
                    curr_row += 1
                    continue

                self.active_row_profiles[display_row] = "Profile 1"
                self.excel.mark_row_status(internal_idx, "Status", "IN PROGRESS")

                # PHASE 2: NST Profile Setup & Launch (Optional)
                if getattr(self, 'auto_launch_profiles', False):
                    country_name = raw_data.get("COUNTRY", "") or raw_data.get("Country", "")
                    session_filename = CountryMapper.get_session_filename(country_name)

                    try:
                        self.proxy_manager.load_session_file(session_filename)
                    except FileNotFoundError:
                        self.log(f"Proxy file {session_filename} not found. Proceeding with default proxy.")

                    proxy = self.proxy_manager.get_random_proxy()
                    proxy_str = proxy.raw_string if proxy else ""

                    # Resolve profile search email/name from specified column or fallbacks
                    sm = SettingsManager()
                    target_col = profile_column or sm.get("nst", "profile_column", "")
                    email = ""
                    if target_col and raw_data.get(target_col):
                        email = str(raw_data.get(target_col)).strip()
                    else:
                        for key in ["Email", "email", "EMAIL", "Username", "username", "User", "user", "Profile", "profile"]:
                            if raw_data.get(key):
                                email = str(raw_data.get(key)).strip()
                                break
                    if not email:
                        email = f"user_{display_row}"

                    self.log(f"Searching & launching NST profile for '{email}'...")

                    ws_url = self.nst.prepare_and_launch(email, proxy_str)
                    if ws_url:
                        self.cdp.connect(ws_url)
                        self.log(f"✅ CDP connected to NST profile '{email}'", "SUCCESS")
                    else:
                        raise Exception(f"Failed to obtain debug URL for NST profile '{email}'")
                else:
                    # Check if existing connection is still responsive
                    is_current_alive = False
                    if getattr(self.cdp, 'ws_url', None) and hasattr(self.cdp, 'is_alive'):
                        is_current_alive = self.cdp.is_alive()

                    # On new rows (or if not alive), probe for active browser window
                    if (not is_current_alive or curr_row > start_row) and needs_cdp:
                        self.log("Probing for running browser debugging port...", "INFO")
                        found_ws = self.nst.find_running_browser_ws_url(target_hwnd=self._target_hwnd)
                        if found_ws:
                            if found_ws != getattr(self.cdp, 'ws_url', None):
                                self.cdp.connect(found_ws)
                                self.log(f"✅ Connected to browser at {found_ws}", "SUCCESS")
                        elif not is_current_alive:
                            self.log("⚠️ No active browser profile detected. Operating on active window.", "WARNING")

                time.sleep(0.3)

                # PHASE 3: Navigation & Dynamic Event Interpolation
                if target_url and getattr(self.cdp, 'ws_url', None):
                    try:
                        self.log(f"Navigating to {target_url} in browser profile...")
                        self.cdp.navigate(target_url)
                        time.sleep(2.5)
                        try:
                            self.cdp.bring_to_front()
                        except Exception:
                            pass
                    except Exception as nav_err:
                        self.log(f"CDP Navigation warning ({nav_err}). Continuing on active page...", "WARNING")
                elif target_url:
                    self.log(f"Operating on active window for {target_url}.", "INFO")
                    self._refocus_target_window()
                    time.sleep(0.3)
                    # For subsequent rows, re-navigate active browser to target_url
                    if curr_row > start_row:
                        self._navigate_active_browser(target_url)
                else:
                    self._refocus_target_window()
                    time.sleep(0.2)

                # Refresh active preset snapshot for each row (supports live switching)
                template_events, template_meta, cur_enabled_steps, row_macro_ver = self._get_active_macro_snapshot(
                    template_events, template_meta
                )

                # Clone template and interpolate variables using CSVDataEngine's smart matching
                events = self._interpolate_events_for_row(template_events, internal_idx)

                # Synchronize current row index with player's CSV engine
                if hasattr(self.player, 'csv_engine') and self.player.csv_engine:
                    self.player.csv_engine.current_row_idx = internal_idx

                # Run the row stage by stage ([Step 1], [Step 2], ...)
                raw_stages = self.split_into_stages(events, metadata=template_meta)
                active_stages = self.filter_enabled_stages(raw_stages, cur_enabled_steps)
                total_stages = len(active_stages)
                self.total_stages = total_stages
                had_playback_issue = False
                row_aborted = False

                # On subsequent rows in semi-automated mode, pause so the user can switch/open browser before Step 1 fills
                if semi_automated and curr_row > start_row:
                    self.current_stage = 0
                    self._is_waiting_stage = True
                    self._stage_event.clear()
                    self._notify_state("WAITING_STAGE", display_row, end_row)
                    if winsound:
                        try:
                            winsound.MessageBeep(winsound.MB_ICONASTERISK)
                        except Exception:
                            pass
                    self.log(f"Ready for Row {display_row}. Switch to browser and click '⏩ Next Step' (or F9) to fill Step 1.")

                    while not self._stage_event.is_set() and not self._stop_requested:
                        fg = get_foreground_window_handle()
                        if fg:
                            fg_title = get_foreground_window_title().lower()
                            if "shohoj macro" not in fg_title and (not self.app_hwnd or fg != self.app_hwnd):
                                self._target_hwnd = fg
                        self._stage_event.wait(timeout=0.2)

                    self._is_waiting_stage = False
                    if self._stop_requested:
                        break

                    # If user switched preset while waiting before Step 1, apply it right now
                    new_tpl_ev, new_tpl_meta, new_en, new_ver = self._get_active_macro_snapshot(
                        template_events, template_meta
                    )
                    if new_ver != row_macro_ver:
                        row_macro_ver = new_ver
                        template_events = new_tpl_ev
                        template_meta = new_tpl_meta
                        cur_enabled_steps = new_en
                        events = self._interpolate_events_for_row(template_events, internal_idx)
                        raw_stages = self.split_into_stages(events, metadata=template_meta)
                        active_stages = self.filter_enabled_stages(raw_stages, cur_enabled_steps)
                        total_stages = len(active_stages)
                        self.total_stages = total_stages
                        self.log(f"🔄 Row {display_row} switched to new preset before Step 1 ({total_stages} stage(s)).", "SUCCESS")

                    # Dynamically bind CDP to the active browser window focused by user
                    if needs_cdp:
                        found_ws = self.nst.find_running_browser_ws_url(target_hwnd=self._target_hwnd)
                        if found_ws and found_ws != getattr(self.cdp, 'ws_url', None):
                            self.cdp.connect(found_ws)
                            self.log(f"🔄 Connected to active browser window for Row {display_row} ({found_ws})", "SUCCESS")

                for stage_idx, (orig_step_no, stage_events) in enumerate(active_stages):
                    stage_no = stage_idx + 1
                    self.current_stage = stage_no
                    if hasattr(self.cdp, 'clear_target_cache'):
                        self.cdp.clear_target_cache()
                    self._notify_state("RUNNING", display_row, end_row)
                    stage_label = f" - Step {orig_step_no}" if len(raw_stages) > 1 else ""

                    # If on checkout/complete/confirmation page when starting Step 1, auto-navigate to ballot registration
                    if orig_step_no == 1 and hasattr(self.cdp, 'get_active_url'):
                        try:
                            cur_url = (self.cdp.get_active_url() or "").lower()
                            if any(k in cur_url for k in ["checkout", "confirmation", "complete", "b2c_1a_signinticketpro"]):
                                default_ballot_url = "https://tickets.cricketworldcup.com/event/ballot-registration-all-fixtures-f7dyds"
                                target_nav = target_url or default_ballot_url
                                self.log(f"Navigating to ballot registration fixtures: {target_nav}")
                                self.cdp.navigate(target_nav)
                                time.sleep(2.0)
                        except Exception:
                            pass

                    if fast_fill:
                        self.log(f"⚡ Fast-filling Row {display_row}{stage_label} (Speed: {speed:.1f}x)...")
                    else:
                        self.log(f"Executing Form-Fill Actions for Row {display_row}{stage_label}...")
                    self._refocus_target_window()
                    time.sleep(0.05 if fast_fill else 0.3)

                    self.player.load_events(stage_events)
                    self.player.play(loops=1, speed=speed, auto_csv_loops=False, fast_fill_mode=fast_fill)

                    while self.player.is_playing() and not self._stop_requested:
                        time.sleep(0.05 if fast_fill else 0.3)

                    if self._stop_requested:
                        break

                    stage_issue = (
                        self.player._stop_requested
                        or getattr(self.player, 'had_step_error', False)
                        or self.player.is_paused()
                    )
                    if stage_issue:
                        had_playback_issue = True
                        if not semi_automated:
                            row_aborted = True
                            break
                        err_detail = getattr(self.player, 'last_error_message', None) or 'Step issue'
                        self.log(f"⚠️ Row {display_row}{stage_label} encountered a step issue ({err_detail}). Fix it manually in the browser, then continue.", "WARNING")

                    # Pause between stages (not after the last one - that's the Mark Done gate)
                    if semi_automated and stage_no < total_stages:
                        self._is_waiting_stage = True
                        self._stage_event.clear()
                        self._notify_state("WAITING_STAGE", display_row, end_row)
                        if winsound:
                            try:
                                winsound.MessageBeep(winsound.MB_ICONASTERISK)
                            except Exception:
                                pass
                        self.log(f"✅ Row {display_row}: Step {stage_no} of {total_stages} done. Click '⏩ Next Step' to run Step {stage_no + 1}.")

                        while not self._stage_event.is_set() and not self._stop_requested:
                            fg = get_foreground_window_handle()
                            if fg:
                                fg_title = get_foreground_window_title().lower()
                                if "shohoj macro" not in fg_title and (not self.app_hwnd or fg != self.app_hwnd):
                                    self._target_hwnd = fg
                            self._stage_event.wait(timeout=0.2)

                        self._is_waiting_stage = False
                        if stage_issue or self.player.is_paused():
                            self.player.stop()
                        if self._stop_requested:
                            break

                if self._stop_requested:
                    self.log("Operation stopped by user.")
                    break

                if row_aborted:
                    self.log(f"Row {display_row} aborted prematurely. [ERROR]")
                    self.excel.mark_row_status(internal_idx, "Status", "❌ ABORTED")
                    curr_row += 1
                    continue

                # Form Integrity Guard: Double-check that First Name, Last Name, Email, Mobile are never left blank
                if hasattr(self.player, 'verify_and_repair_form'):
                    try:
                        repaired = self.player.verify_and_repair_form(events, internal_idx)
                        if repaired:
                            self.log(f"🛡️ Form Integrity Guard auto-healed: {', '.join(repaired)}", "SUCCESS")
                    except Exception as audit_err:
                        self.log(f"Integrity check notice: {audit_err}", "DEBUG")

                # PHASE 4: Semi-Automated Pause & Manual Intervention
                if semi_automated:
                    self._is_waiting_manual = True
                    self._manual_resume_event.clear()
                    self._notify_state("WAITING_MANUAL", display_row, end_row)

                    # Audio Chime
                    if winsound:
                        try:
                            winsound.MessageBeep(winsound.MB_ICONASTERISK)
                        except Exception:
                            pass

                    if not had_playback_issue:
                        self.log(f"🔔 Row {display_row} filled! Waiting for manual check (QR / Checkbox)... Hit F9 or click 'Done' to continue.")

                    if self.on_waiting_manual_step:
                        try:
                            self.on_waiting_manual_step(display_row)
                        except Exception:
                            pass

                    # Block until user hits Done (F9) or Stop, tracking target window while user interacts
                    while not self._manual_resume_event.is_set() and not self._stop_requested:
                        fg = get_foreground_window_handle()
                        if fg:
                            fg_title = get_foreground_window_title().lower()
                            if "shohoj macro" not in fg_title and (not self.app_hwnd or fg != self.app_hwnd):
                                self._target_hwnd = fg
                        self._manual_resume_event.wait(timeout=0.2)

                    self._is_waiting_manual = False

                    # Cleanly terminate paused player thread to prevent thread overlap on next row
                    if had_playback_issue or self.player.is_paused():
                        self.player.stop()

                    if self._stop_requested:
                        self.log(f"Row {display_row} stopped during manual step.")
                        self.excel.mark_row_status(internal_idx, "Status", "❌ STOPPED")
                        break

                    conf_word = self._current_conf_word or "Complete"
                    action = self._current_action or "➡️ Move to Next Row"
                else:
                    conf_word = self._current_conf_word or "DONE"
                    action = self._current_action or "➡️ Move to Next Row"

                # PHASE 5: Persist Row Status Tag
                self.log(f"Row {display_row} marked as '{conf_word}'. Saving to disk...")
                self.excel.mark_row_status(internal_idx, "Status", conf_word)

                # Save Progress State
                csv_path = getattr(self.excel, 'filepath', None)
                if csv_path:
                    csv_name = os.path.basename(csv_path)
                    sm = SettingsManager()
                    sm.config.setdefault("csv_states", {})[csv_name] = display_row + 1
                    sm.save()

                # PHASE 6: Handle Completion Action
                if "Repeat" in action:
                    self.log(f"Action: Repeating same Row {display_row} on next cycle.")
                    # Keep curr_row the same
                elif "Pause" in action:
                    self.log(f"Action: Pausing before next row. Hit F9 or Resume to begin Row {display_row + 1}.")
                    curr_row += 1
                    if curr_row <= end_row and not self._stop_requested:
                        self._is_waiting_manual = True
                        self._manual_resume_event.clear()
                        self._notify_state("WAITING_MANUAL", curr_row, end_row)
                        self._manual_resume_event.wait()
                        self._is_waiting_manual = False
                        if self._stop_requested:
                            break
                else:
                    # Move to Next Row
                    curr_row += 1

                # Teardown Profile if managed
                if getattr(self, 'auto_launch_profiles', False):
                    self.cdp.disconnect()
                    if SettingsManager().get("nst", "auto_close_profile", True):
                        self.nst.stop_profile()

            except Exception as e:
                err_str = str(e)
                self.log(f"Error on row {display_row}: {err_str}", "ERROR")
                self.excel.mark_row_status(internal_idx, "Status", f"❌ ERROR: {err_str[:40]}")

                try:
                    if getattr(self, 'auto_launch_profiles', False):
                        self.cdp.disconnect()
                except Exception:
                    pass

                # Circuit Breaker: If connection failed/refused, halt immediately!
                err_lower = err_str.lower()
                is_fatal_conn = any(t in err_lower for t in ["econnrefused", "connection refused", "targetclosederror", "cannot connect to cdp"])
                if is_fatal_conn:
                    self.log("🚨 Browser connection disconnected or refused! Halting bulk execution to protect your dataset.", "ERROR")
                    if hasattr(self.cdp, 'disconnect'):
                        self.cdp.disconnect()
                    break

                # Semi-automated error pause: Give the user control instead of skipping rows!
                if semi_automated and not self._stop_requested:
                    self.log(f"⚠️ Row {display_row} encountered an error. Pausing execution. Check page and hit F9 to continue, or click Stop.", "WARNING")
                    self._is_waiting_manual = True
                    self._manual_resume_event.clear()
                    self._notify_state("WAITING_MANUAL", display_row, end_row)
                    while not self._manual_resume_event.is_set() and not self._stop_requested:
                        fg = get_foreground_window_handle()
                        if fg:
                            fg_title = get_foreground_window_title().lower()
                            if "shohoj macro" not in fg_title and (not self.app_hwnd or fg != self.app_hwnd):
                                self._target_hwnd = fg
                        self._manual_resume_event.wait(timeout=0.2)
                    self._is_waiting_manual = False
                    if self._stop_requested:
                        break

                curr_row += 1

        if self._stop_requested:
            self._notify_state("STOPPED")
            self.log("Operation Stopped.")
        else:
            self._notify_state("FINISHED")
            self.log("Operation Finished.")
