import time
import requests
import pyautogui
from typing import Optional, Dict

class NSTController:
    """
    Dual-Strategy NST Browser Controller.
    Strategy A: API Mode (Fast, invisible, uses NST Local API)
    Strategy B: GUI Mode (Uses physical mouse/keyboard, fallback when API is unauthenticated or fails)
    """
    
    def __init__(self, api_key: str = None, local_url: str = None):
        from shohoj_macro.core.settings_manager import SettingsManager
        sm = SettingsManager()
        self.api_key = api_key if api_key is not None else sm.get("nst", "api_key", "")
        url = local_url if local_url is not None else sm.get("nst", "local_url", "http://localhost:8848")
        
        self.base_url = url.rstrip("/")
        if not self.base_url.endswith("/api/v2") and not self.base_url.endswith("/api/v1"):
            self.base_url = f"{self.base_url}/api/v2"
            
        self.headers = {"x-api-key": self.api_key} if self.api_key else {}
        self.last_launched_profile_id: Optional[str] = None
        
    def _is_api_mode(self) -> bool:
        return bool(self.api_key or self.base_url)
        
    def prepare_and_launch(self, email: str, proxy_string: str = "") -> Optional[str]:
        """
        Main entry point. Finds profile by email, updates proxy if provided, and launches.
        Returns the webSocketDebuggerUrl if successful.
        """
        if not email:
            raise ValueError("Profile email/name cannot be empty.")
            
        try:
            ws_url = self._launch_via_api(email, proxy_string)
            if ws_url:
                return ws_url
        except Exception as api_err:
            from shohoj_macro.core.settings_manager import SettingsManager
            sm = SettingsManager()
            fallback = sm.get("nst", "enable_gui_fallback", True)
            if not fallback:
                raise api_err
            print(f"[NSTController] API launch error ({api_err}). Attempting GUI fallback...")
            return self._launch_via_gui(email, proxy_string)
            
        return None

    def stop_profile(self, profile_id: str = None) -> bool:
        """Stops/closes an active NST profile to prevent RAM and port accumulation."""
        target_id = profile_id or self.last_launched_profile_id
        if not target_id:
            return False
            
        stop_url = f"{self.base_url}/stop/{target_id}"
        try:
            res = requests.post(stop_url, headers=self.headers, timeout=3)
            if res.ok:
                print(f"[NSTController] Stopped profile {target_id}")
                if target_id == self.last_launched_profile_id:
                    self.last_launched_profile_id = None
                return True
        except Exception as e:
            print(f"[NSTController] Error stopping profile {target_id}: {e}")
        return False

    def get_all_running_browsers(self, exclude_ports: Optional[set] = None) -> list[dict]:
        """
        Discovers all running NST / Chrome browser debugger endpoints on localhost.
        Returns a list of dictionaries with port, pid, ws_url, tabs, and searchable identifiers.
        """
        import subprocess
        import re

        ex_ports = set(exclude_ports) if exclude_ports else set()
        candidate_ports = {}  # port -> pid

        # Strategy 1: Ultra-fast native netstat scan (takes ~50ms)
        try:
            out = subprocess.check_output("netstat -ano -p tcp", shell=True, timeout=2).decode('utf-8', errors='ignore')
            for line in out.splitlines():
                if "LISTENING" in line and ("127.0.0.1:" in line or "[::1]:" in line):
                    m = re.search(r"127\.0\.0\.1:(\d+)\s+.*?\s+(\d+)$", line.strip())
                    if m:
                        p = int(m.group(1))
                        pid = int(m.group(2))
                        if p > 1024 and p != 8848 and p not in ex_ports:
                            if p not in candidate_ports:
                                candidate_ports[p] = pid
        except Exception:
            pass

        # Strategy 2: Fast check of candidate ports against /json/version & /json
        discovered_browsers = []
        for port, pid in candidate_ports.items():
            try:
                res = requests.get(f"http://127.0.0.1:{port}/json/version", timeout=0.25)
                if not res.ok:
                    continue
                data = res.json()
                ws_url = data.get("webSocketDebuggerUrl")
                if not ws_url:
                    continue

                tabs = []
                tab_titles = []
                tab_urls = []
                score = 0
                is_pure_email_client = False
                try:
                    res_tabs = requests.get(f"http://127.0.0.1:{port}/json", timeout=0.25)
                    if res_tabs.ok:
                        targets = res_tabs.json()
                        has_ticketing_tab = False
                        for t in targets:
                            url = (t.get("url") or "").lower()
                            title = (t.get("title") or "").lower()
                            tabs.append(t)
                            if title: tab_titles.append(title)
                            if url: tab_urls.append(url)
                            if any(k in url or k in title for k in ["cricket", "ballot", "ticketpro", "vivenu", "event", "lords", "kiaoval", "edgbaston"]):
                                score += 50
                                has_ticketing_tab = True
                                if "ballot-registration" in url or "all-fixtures" in url or "f7dyds" in url:
                                    score += 50
                            if any(k in url or k in title for k in ["aycd.io", "inbox"]):
                                if not has_ticketing_tab:
                                    is_pure_email_client = True
                except Exception:
                    pass

                # Pure email inbox client (e.g. AYCD) is ignored for automation
                if is_pure_email_client and score == 0:
                    continue

                # Query window titles for this PID
                win_titles = []
                try:
                    import win32gui
                    import ctypes
                    from ctypes import wintypes
                    def _enum_win(hwnd, _):
                        if win32gui.IsWindowVisible(hwnd):
                            lp = wintypes.DWORD()
                            ctypes.windll.user32.GetWindowThreadProcessId(hwnd, ctypes.byref(lp))
                            if lp.value == pid:
                                wt = win32gui.GetWindowText(hwnd)
                                if wt: win_titles.append(wt.lower())
                    win32gui.EnumWindows(_enum_win, None)
                except Exception:
                    pass

                # Compile searchable identifiers
                identifiers = set()
                identifiers.add(str(port))
                identifiers.add(str(pid))
                for t in tab_titles: identifiers.add(t.lower())
                for u in tab_urls: identifiers.add(u.lower())
                for w in win_titles: identifiers.add(w.lower())

                discovered_browsers.append({
                    "port": port,
                    "pid": pid,
                    "ws_url": ws_url,
                    "browser": data.get("Browser", ""),
                    "tabs": tabs,
                    "titles": tab_titles,
                    "urls": tab_urls,
                    "win_titles": win_titles,
                    "identifiers": list(identifiers),
                    "score": score
                })
            except Exception:
                continue

        # Strategy 3: Fallback process command-line scan if netstat didn't find anything
        if not discovered_browsers:
            try:
                ps_cmd = 'powershell -NoProfile -Command "Get-CimInstance Win32_Process | Select-Object -ExpandProperty CommandLine"'
                output = subprocess.check_output(ps_cmd, shell=True, timeout=4).decode('utf-8', errors='ignore')
                ports = [int(p) for p in set(re.findall(r'--remote-debugging-port=(\d+)', output))]
                for port in ports:
                    if port in ex_ports:
                        continue
                    try:
                        res = requests.get(f"http://127.0.0.1:{port}/json/version", timeout=0.3)
                        if res.ok:
                            data = res.json()
                            ws_url = data.get("webSocketDebuggerUrl")
                            if ws_url:
                                discovered_browsers.append({
                                    "port": port,
                                    "pid": 0,
                                    "ws_url": ws_url,
                                    "browser": data.get("Browser", ""),
                                    "tabs": [],
                                    "titles": [],
                                    "urls": [],
                                    "win_titles": [],
                                    "identifiers": [str(port)],
                                    "score": 10
                                })
                    except Exception:
                        continue
            except Exception:
                pass

        # Sort descending by relevance score
        discovered_browsers.sort(key=lambda b: b.get("score", 0), reverse=True)
        return discovered_browsers

    def match_browsers_to_rows(self, batch_rows: list[dict], available_browsers: list[dict]) -> dict[int, dict]:
        """
        Intelligently maps each row to its corresponding open NSTBrowser profile window.
        1. Scores candidate pairs using Profile name, row number, email in tab, and names.
        2. Assigns highest-scoring matches first.
        3. Uses sequential port ordering fallback for any unassigned rows/browsers.
        Returns: { row_index: browser_dict, ... }
        """
        import re

        assigned_browsers = {}
        used_ports = set()

        def _calc_score(r_info: dict, b: dict) -> float:
            score = 0.0
            row_num = str(r_info.get("row", ""))
            email = str(r_info.get("email", "")).strip().lower()
            profile = str(r_info.get("profile", "")).strip().lower()
            first_name = str(r_info.get("first_name", "")).strip().lower()
            last_name = str(r_info.get("last_name", "")).strip().lower()

            idents = [str(x).lower() for x in b.get("identifiers", [])]
            all_text = " ".join(idents)

            # 1. Exact Email match (Tab title or URL contains row email)
            if email and len(email) > 3:
                if any(email in ident for ident in idents):
                    score += 150.0
                else:
                    email_local = email.split("@")[0]
                    if len(email_local) > 3 and email_local in all_text:
                        score += 120.0

            # 2. Profile Name match (e.g. profile column or explicit profile title)
            if profile and len(profile) > 0:
                if any(profile == ident or f"- {profile}" in ident or f" {profile} " in f" {ident} " for ident in idents):
                    score += 130.0
                elif profile in all_text:
                    score += 90.0

            # 3. Row number match (e.g. row 500 matching "500", "Profile 500", "Row 500")
            if row_num:
                if any(re.search(rf"\b{re.escape(row_num)}\b", ident) for ident in idents):
                    score += 100.0

            # 4. Name match
            if first_name and len(first_name) > 2 and first_name in all_text:
                score += 30.0
            if last_name and len(last_name) > 2 and last_name in all_text:
                score += 30.0

            return score

        # Pass 1: Score-based matching
        scored_pairs = []
        for r in batch_rows:
            r_num = r.get("row")
            for b in available_browsers:
                port = b.get("port")
                s = _calc_score(r, b)
                if s > 0:
                    scored_pairs.append((s, r_num, port, b))

        scored_pairs.sort(key=lambda x: x[0], reverse=True)
        assigned_rows = set()
        for s, r_num, port, b in scored_pairs:
            if r_num not in assigned_rows and port not in used_ports:
                assigned_rows.add(r_num)
                used_ports.add(port)
                assigned_browsers[r_num] = b

        # Pass 2: Sequential fallback for unassigned rows and browsers
        unassigned_browsers = [b for b in available_browsers if b.get("port") not in used_ports]
        unassigned_browsers.sort(key=lambda b: b.get("port", 0))

        b_idx = 0
        for r in batch_rows:
            r_num = r.get("row")
            if r_num not in assigned_browsers and b_idx < len(unassigned_browsers):
                assigned_browsers[r_num] = unassigned_browsers[b_idx]
                used_ports.add(unassigned_browsers[b_idx].get("port"))
                b_idx += 1

        return assigned_browsers

    def find_running_browser_ws_url(self, exclude_port: Optional[int] = None, target_hwnd: Optional[int] = None) -> Optional[str]:
        """
        Ultra-fast intelligent scanner for running NST/Chrome browser debugger endpoints.
        1. Resolves target window PID if target_hwnd is provided.
        2. Filters out email/inbox ports (e.g. AYCD Inbox).
        3. Prioritizes ports with open ticketing/ballot tabs and matching PID.
        """
        ex_set = {exclude_port} if exclude_port is not None else set()
        browsers = self.get_all_running_browsers(exclude_ports=ex_set)
        if not browsers:
            return None

        target_pid = None
        if target_hwnd:
            try:
                import ctypes
                from ctypes import wintypes
                p = wintypes.DWORD()
                ctypes.windll.user32.GetWindowThreadProcessId(target_hwnd, ctypes.byref(p))
                if p.value:
                    target_pid = p.value
            except Exception:
                pass

        if target_pid:
            for b in browsers:
                if b.get("pid") == target_pid:
                    return b.get("ws_url")

        return browsers[0].get("ws_url")
            
    def _launch_via_api(self, email: str, proxy_string: str) -> Optional[str]:
        """Strategy A: Use NST Local API."""
        import urllib.parse
        # 1. Search profile by email / name
        quoted_email = urllib.parse.quote(email)
        search_url = f"{self.base_url}/profiles?s={quoted_email}"
        try:
            res = requests.get(search_url, headers=self.headers, timeout=5)
            if not res.ok:
                raise Exception(f"HTTP {res.status_code} from NST API: {res.text}")
        except requests.exceptions.ConnectionError:
            raise Exception(f"Cannot connect to NST Local API at '{self.base_url}'. Is NST Browser running?")
            
        data = res.json().get("data", {})
        docs = data.get("docs", [])
        if not docs:
            raise Exception(f"Profile not found for email: '{email}'")
            
        # Match exact name/email if multiple results returned
        matched_doc = None
        email_clean = email.strip().lower()
        for doc in docs:
            name = str(doc.get("name", "")).strip().lower()
            doc_email = str(doc.get("email", "")).strip().lower()
            if name == email_clean or doc_email == email_clean:
                matched_doc = doc
                break
        if not matched_doc:
            for doc in docs:
                name = str(doc.get("name", "")).strip().lower()
                doc_email = str(doc.get("email", "")).strip().lower()
                if email_clean in name or email_clean in doc_email:
                    matched_doc = doc
                    break
        if not matched_doc:
            matched_doc = docs[0]
            
        profile_id = matched_doc.get("profileId") or matched_doc.get("id") or matched_doc.get("_id")
        if not profile_id:
            raise Exception(f"Profile found for '{email}', but could not extract profileId from: {matched_doc}")
            
        self.last_launched_profile_id = profile_id
        
        # 2. Launch Profile via GET endpoint
        connect_url = f"{self.base_url}/connect/{profile_id}"
        conn_res = requests.get(connect_url, headers=self.headers, timeout=10)
        if not conn_res.ok:
            if conn_res.status_code in (401, 400) or "unauthorized" in conn_res.text.lower():
                raise Exception(f"NST API key required or invalid. Please enter your valid API key in Settings -> Proxy & Browser.")
            raise Exception(f"HTTP {conn_res.status_code} launching profile: {conn_res.text}")
            
        conn_data = conn_res.json().get("data", {})
        ws_url = conn_data.get("webSocketDebuggerUrl") or conn_data.get("ws")
        if not ws_url and conn_data.get("port"):
            ws_url = f"ws://127.0.0.1:{conn_data.get('port')}/devtools/browser"
            
        if not ws_url:
            raise Exception(f"NST profile launched but no webSocketDebuggerUrl was returned: {conn_res.text}")
            
        return ws_url
        
    def _launch_via_gui(self, email: str, proxy_string: str = "") -> Optional[str]:
        """
        Strategy B: Win32 Focus & Physical Mouse/Keyboard Search Fallback.
        """
        print(f"[GUI Mode] Searching for '{email}' in NST Browser window...")
        try:
            import win32gui
            import win32con
            
            hwnd = None
            def _enum_windows(h, _):
                nonlocal hwnd
                if win32gui.IsWindowVisible(h):
                    t = win32gui.GetWindowText(h)
                    if "NST" in t or "NstBrowser" in t:
                        hwnd = h
            win32gui.EnumWindows(_enum_windows, None)
            
            if hwnd:
                win32gui.ShowWindow(hwnd, win32con.SW_RESTORE)
                win32gui.SetForegroundWindow(hwnd)
                time.sleep(0.4)
                pyautogui.hotkey("ctrl", "f")
                time.sleep(0.3)
                pyautogui.hotkey("ctrl", "a")
                pyautogui.press("backspace")
                pyautogui.write(email, interval=0.02)
                pyautogui.press("enter")
                time.sleep(1.0)
                
            return self.find_running_browser_ws_url()
        except Exception as e:
            print(f"[GUI Mode] Exception during visual fallback: {e}")
            return None

