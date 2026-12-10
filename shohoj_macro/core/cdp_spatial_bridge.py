from typing import Dict, Tuple, Optional
from playwright.sync_api import sync_playwright, Browser, BrowserContext, Page
import socket
import json
import base64
import os
import requests
import contextlib
import time
import asyncio
from concurrent.futures import ThreadPoolExecutor

def _safe_sync_playwright(callback, *args, **kwargs):
    """
    Executes a callback that uses sync_playwright.
    If an asyncio event loop is already running in the current thread (e.g. from an
    active Playwright session or an async framework), calling sync_playwright() on
    the same thread raises:
        'Error: It looks like you are using Playwright Sync API inside the asyncio loop.'
    In that case, this helper delegates execution to a clean single-threaded worker
    thread where no asyncio loop is running.
    """
    has_loop = False
    try:
        asyncio.get_running_loop()
        has_loop = True
    except RuntimeError:
        has_loop = False

    if has_loop:
        with ThreadPoolExecutor(max_workers=1) as pool:
            future = pool.submit(callback, *args, **kwargs)
            return future.result()
    else:
        return callback(*args, **kwargs)

def _recv_exact(s: socket.socket, n: int) -> bytes:
    """Safely reads exactly n bytes from socket, preventing packet fragmentation errors."""
    buf = bytearray()
    while len(buf) < n:
        chunk = s.recv(n - len(buf))
        if not chunk:
            break
        buf.extend(chunk)
    return bytes(buf)

def _read_ws_frame(s: socket.socket) -> Optional[bytearray]:
    """Reads a single WebSocket frame and decodes unmasked payload."""
    try:
        b = _recv_exact(s, 2)
        if len(b) < 2:
            return None
        b1, b2 = b[0], b[1]
        l = b2 & 0x7F
        if l == 126:
            ext_len = _recv_exact(s, 2)
            if len(ext_len) < 2:
                return None
            l = int.from_bytes(ext_len, byteorder='big')
        elif l == 127:
            ext_len = _recv_exact(s, 8)
            if len(ext_len) < 8:
                return None
            l = int.from_bytes(ext_len, byteorder='big')
        is_masked = bool(b2 & 0x80)
        mask_key = None
        if is_masked:
            mask_key = _recv_exact(s, 4)
            if len(mask_key) < 4:
                return None
        payload = bytearray(_recv_exact(s, l))
        if len(payload) < l:
            return None
        if is_masked and mask_key:
            for i in range(len(payload)):
                payload[i] ^= mask_key[i % 4]
        return payload
    except Exception:
        return None

def _raw_ws_eval(ws_url: str, js_code: str, timeout_sec: float = 0.4):
    """Executes JS directly on a target WebSocket via raw TCP, completely bypassing OOPIF/Playwright restrictions."""
    try:
        if not ws_url: return None
        port = ws_url.split(":")[2].split("/")[0]
        path = "/" + ws_url.split("/", 3)[-1]
        
        s = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        s.settimeout(timeout_sec)
        s.connect(("127.0.0.1", int(port)))
        
        sec_key = base64.b64encode(os.urandom(16)).decode('utf-8')
        req = (
            f"GET {path} HTTP/1.1\r\n"
            f"Host: 127.0.0.1:{port}\r\n"
            f"Upgrade: websocket\r\n"
            f"Connection: Upgrade\r\n"
            f"Sec-WebSocket-Key: {sec_key}\r\n"
            f"Sec-WebSocket-Version: 13\r\n\r\n"
        )
        s.sendall(req.encode('utf-8'))
        resp = s.recv(1024).decode('utf-8', errors='ignore')
        if "101" not in resp:
            s.close()
            return None
            
        msg = json.dumps({
            "id": 1,
            "method": "Runtime.evaluate",
            "params": {
                "expression": js_code,
                "returnByValue": True,
                "awaitPromise": True
            }
        })
        
        data = msg.encode('utf-8')
        length = len(data)
        frame = bytearray()
        frame.append(0x81)
        mask_key = os.urandom(4)
        if length <= 125:
            frame.append(0x80 | length)
        elif length <= 65535:
            frame.append(0x80 | 126)
            frame.extend(length.to_bytes(2, byteorder='big'))
        else:
            frame.append(0x80 | 127)
            frame.extend(length.to_bytes(8, byteorder='big'))
        frame.extend(mask_key)
        masked_data = bytearray(length)
        for i in range(length):
            masked_data[i] = data[i] ^ mask_key[i % 4]
        frame.extend(masked_data)
        
        s.sendall(bytes(frame))
        
        start_t = time.time()
        while time.time() - start_t < timeout_sec:
            payload = _read_ws_frame(s)
            if payload is None:
                break
            try:
                res_json = json.loads(payload.decode('utf-8', errors='ignore'))
                if res_json.get("id") == 1:
                    s.close()
                    return res_json.get("result", {}).get("result", {}).get("value")
            except Exception:
                pass
        s.close()
        return None
    except Exception:
        return None

def _raw_ws_call(ws_url: str, method: str, params: dict, timeout_sec: float = 1.0):
    """Executes a CDP method directly via raw WebSocket TCP (e.g. Page.captureScreenshot)."""
    try:
        if not ws_url: return None
        port = ws_url.split(":")[2].split("/")[0]
        path = "/" + ws_url.split("/", 3)[-1]
        
        s = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        s.settimeout(timeout_sec)
        s.connect(("127.0.0.1", int(port)))
        
        sec_key = base64.b64encode(os.urandom(16)).decode('utf-8')
        req = (
            f"GET {path} HTTP/1.1\r\n"
            f"Host: 127.0.0.1:{port}\r\n"
            f"Upgrade: websocket\r\n"
            f"Connection: Upgrade\r\n"
            f"Sec-WebSocket-Key: {sec_key}\r\n"
            f"Sec-WebSocket-Version: 13\r\n\r\n"
        )
        s.sendall(req.encode('utf-8'))
        resp = s.recv(1024).decode('utf-8', errors='ignore')
        if "101" not in resp:
            s.close()
            return None
            
        msg = json.dumps({
            "id": 100,
            "method": method,
            "params": params
        })
        data = msg.encode('utf-8')
        length = len(data)
        frame = bytearray()
        frame.append(0x81)
        mask_key = os.urandom(4)
        if length <= 125:
            frame.append(0x80 | length)
        elif length <= 65535:
            frame.append(0x80 | 126)
            frame.extend(length.to_bytes(2, byteorder='big'))
        else:
            frame.append(0x80 | 127)
            frame.extend(length.to_bytes(8, byteorder='big'))
        frame.extend(mask_key)
        masked_data = bytearray(length)
        for i in range(length):
            masked_data[i] = data[i] ^ mask_key[i % 4]
        frame.extend(masked_data)
        s.sendall(bytes(frame))
        
        start_t = time.time()
        while time.time() - start_t < timeout_sec:
            payload = _read_ws_frame(s)
            if payload is None:
                break
            try:
                res_json = json.loads(payload.decode('utf-8', errors='ignore'))
                if res_json.get("id") == 100:
                    s.close()
                    return res_json.get("result")
            except Exception:
                pass
        s.close()
        return None
    except Exception:
        return None

def _raw_ws_eval_all_targets(base_ws_url: str, js_code: str, stop_on_success: bool = False, timeout_sec: float = 0.35):
    """
    Fetches all targets from /json/list (or /json) and evaluates JS on each page/iframe target via raw WS.
    If stop_on_success is True, immediately returns (True, working_ws_url) on first match.
    Prioritizes embedded ballot/survey form iframes over host top page, and filters trackers.
    """
    if not base_ws_url:
        return (False, None) if stop_on_success else []
    try:
        port = base_ws_url.split(":")[2].split("/")[0]
        targets = []
        try:
            res = requests.get(f"http://127.0.0.1:{port}/json/list", timeout=0.8)
            if res.ok:
                targets = res.json()
        except Exception:
            pass
        if not targets:
            try:
                res_alt = requests.get(f"http://127.0.0.1:{port}/json", timeout=0.8)
                if res_alt.ok:
                    targets = res_alt.json()
            except Exception:
                pass
        if not targets:
            return (False, None) if stop_on_success else []
        results = []
        found_boolean = False
        working_ws = None

        # Filter and rank targets: prioritize embedded ballot/survey iframes and ballot pages
        valid_targets = []
        for t in targets:
            ws_url = t.get("webSocketDebuggerUrl")
            t_type = t.get("type")
            t_url = (t.get("url") or "").lower()
            if not ws_url or t_type not in ("page", "iframe"):
                continue
            # Skip tracker / ad iframes
            if any(ign in t_url for ign in ("flashtalking", "twitter.com", "doubleclick", "google-analytics", "googletagmanager", "facebook.net")):
                continue
            
            # Compute priority score (higher score = evaluated first)
            score = 0
            if t_type == "iframe":
                score += 15
                if any(kw in t_url for kw in ("ballot", "survey", "surreycricket", "edgbaston", "p/1a", "ticket", "form")):
                    score += 20
            elif t_type == "page":
                score += 10
                if any(kw in t_url for kw in ("ballot", "survey", "ticket", "cricket")):
                    score += 10

            valid_targets.append((score, t))

        # Sort descending by priority score
        valid_targets.sort(key=lambda x: x[0], reverse=True)

        for _, t in valid_targets:
            ws_url = t.get("webSocketDebuggerUrl")
            val = _raw_ws_eval(ws_url, js_code, timeout_sec=timeout_sec)
            if val is True:
                found_boolean = True
                working_ws = ws_url
                if stop_on_success:
                    return True, ws_url
            elif isinstance(val, list):
                results.extend(val)
            elif isinstance(val, dict):
                results.append(val)
        if stop_on_success:
            return found_boolean, working_ws
        if found_boolean:
            return True
        return results
    except Exception:
        return (False, None) if stop_on_success else []

def find_email_otp(target_email: str = None, timeout_sec: float = 2.0) -> Optional[str]:
    """
    Fast discovery of 6-digit email verification code:
    1. Queries Shohoj Mail's local HTTP bridge (http://127.0.0.1:5055/api/otp) if running.
    2. Falls back to scanning open localhost browser sessions (AYCD Inbox, webmail tabs).
    """
    try:
        from shohoj_macro.core.shohoj_mail_bridge import fetch_otp_from_shohoj_mail

        mail_hit = fetch_otp_from_shohoj_mail(
            target_email=target_email,
            trigger_sync=bool(target_email),
            timeout=min(0.8, timeout_sec),
        )
        if mail_hit and mail_hit.get("otp_code"):
            return str(mail_hit["otp_code"])
    except Exception:
        pass

    try:
        out = subprocess.check_output('netstat -ano -p tcp', shell=True).decode('utf-8', errors='ignore')
    except Exception:
        return None

    ports = []
    for line in out.splitlines():
        if 'LISTENING' in line and '127.0.0.1:' in line:
            m = re.search(r'127\.0\.0\.1:(\d+)', line)
            if m:
                p = int(m.group(1))
                if p > 1024 and p != 8848:
                    ports.append(p)

    for port in ports:
        try:
            r = requests.get(f"http://127.0.0.1:{port}/json", timeout=0.2)
            if not r.ok: continue
            targets = r.json()
            for t in targets:
                url = (t.get("url") or "").lower()
                title = (t.get("title") or "").lower()
                if any(k in url or k in title for k in ["inbox", "mail", "aycd", "verification"]):
                    ws_url = t.get("webSocketDebuggerUrl")
                    if ws_url:
                        js = "document.body ? document.body.innerText : ''"
                        body = _raw_ws_eval(ws_url, js, timeout_sec=0.3)
                        if body and ("code" in body.lower() or "verify" in body.lower()):
                            # Search for 6-digit code
                            codes = re.findall(r'(?:Your code is|verification code is|is:)\s*[:\s]*(\d{6})', body, re.IGNORECASE)
                            if not codes:
                                codes = re.findall(r'\b(\d{6})\b', body)
                            if codes:
                                if target_email and len(target_email) > 3:
                                    if target_email.lower() in body.lower():
                                        return codes[0]
                                else:
                                    return codes[0]
        except Exception:
            continue
    return None

def _build_dom_action_js(sel_input: str, val_input: Optional[str] = None) -> str:
    """
    Builds bulletproof direct DOM action JavaScript.
    Handles:
    - Safe evaluation for both raw CDP strings and Playwright [sel, val] parameters
    - Pseudo-selector :has-text("...") and :has-text('...') support in pure DOM
    - Deep query selector traversal across open Shadow DOM roots
    - Comma-separated selector lists and CSS ID selectors starting with digits (e.g. #19_10)
    - Compound pattern matching (e.g. 19_10 -> name="19" + value="10")
    - Label and semantic fallbacks (Gender, Date of Birth, Match Days 1-5, Hospitality, The Hundred, Consent)
    - Container unwrapping (divs wrapping <select>, <input type="checkbox">, etc.)
    - Bulletproof checkbox/radio checking without inversion
    - Exact and word-bounded Gender matching (Male vs Female never colliding)
    - Resilient boolean ('No' / 'Yes') option matching
    - Automatic ISO-8601 date conversion for HTML5 date inputs
    - Synthetic property descriptor setters (HTMLSelectElement, HTMLInputElement, HTMLTextAreaElement) and full composed event dispatching
    """
    if sel_input == "sel":
        sel_js_eval = "(typeof sel !== 'undefined' && sel !== null) ? String(sel) : ''"
    else:
        s = str(sel_input or "")
        if len(s) >= 2 and s.startswith('"') and s.endswith('"'):
            try:
                s = json.loads(s)
            except Exception:
                s = s[1:-1]
        sel_js_eval = json.dumps(s)

    if val_input == "val":
        val_js_eval = "(typeof val !== 'undefined' && val !== null) ? String(val) : ''"
    elif val_input is None:
        val_js_eval = '""'
    else:
        v = str(val_input)
        if len(v) >= 2 and v.startswith('"') and v.endswith('"'):
            try:
                v = json.loads(v)
            except Exception:
                v = v[1:-1]
        val_js_eval = json.dumps(v)

    js_tpl = r"""
            let el = null;
            let selStr = __SEL_JS_EVAL__;
            let valStr = __VAL_JS_EVAL__;
            let lowerSel = (selStr || '').toLowerCase();
            let lowerVal = (valStr || '').toLowerCase();

            let isVisible = (elem) => elem && (elem.offsetParent !== null || elem.offsetWidth > 0 || elem.offsetHeight > 0 || (elem.getClientRects && elem.getClientRects().length > 0));

            // Helper for deep Shadow DOM querying
            let deepQuery = (selector, root = document) => {
                if (!root) return null;
                try {
                    let found = root.querySelector(selector);
                    if (found) return found;
                } catch(e) {}
                let walker = document.createTreeWalker(root, NodeFilter.SHOW_ELEMENT, null, false);
                let n;
                while (n = walker.nextNode()) {
                    if (n.shadowRoot) {
                        let f = deepQuery(selector, n.shadowRoot);
                        if (f) return f;
                    }
                }
                return null;
            };

            // Strict Repeat Email Guard: Never fill repeat email input unless explicitly asked for repeat email
            let isRepeatEmailElem = (elem) => {
                if (!elem) return false;
                let p = (elem.getAttribute('placeholder') || '').toLowerCase();
                let n = (elem.getAttribute('name') || '').toLowerCase();
                let id = (elem.getAttribute('id') || '').toLowerCase();
                let s = (elem.getAttribute('slug') || '').toLowerCase();
                let aria = (elem.getAttribute('aria-label') || '').toLowerCase();
                let l = (elem.closest('label, .field, .form-group, div')?.innerText || '').toLowerCase();
                return p.includes('repeat email') || p.includes('repeat_email') || p.includes('confirm email')
                    || n.includes('repeatemail') || n.includes('repeat_email') || n.includes('confirmemail')
                    || id.includes('repeatemail') || id.includes('repeat_email') || id.includes('confirmemail')
                    || s.includes('repeat_email') || s.includes('repeatemail')
                    || aria.includes('repeat email') || aria.includes('confirm email')
                    || /repeat\s*email|confirm\s*email/i.test(l);
            };

            // Strict Email Guard: Identifies primary and repeat email inputs
            let isEmailElem = (elem) => {
                if (!elem) return false;
                if (elem.type === 'email') return true;
                let p = (elem.getAttribute('placeholder') || '').toLowerCase();
                let n = (elem.getAttribute('name') || '').toLowerCase();
                let id = (elem.getAttribute('id') || '').toLowerCase();
                let s = (elem.getAttribute('slug') || '').toLowerCase();
                let aria = (elem.getAttribute('aria-label') || '').toLowerCase();
                return p.includes('email') || n.includes('email') || id.includes('email') || s.includes('email') || aria.includes('email');
            };

            // Helper for :has-text("...") matching
            let findByHasTextOrSelector = (s) => {
                if (!s) return null;
                let trimmed = s.trim();
                if (!trimmed) return null;

                if (trimmed.includes(':has-text(')) {
                    let m = trimmed.match(/^(.*?):has-text\((["']?)(.*?)\2\)(.*)$/);
                    if (m) {
                        let baseTag = m[1].trim() || '*';
                        let matchText = m[3].trim().toLowerCase();
                        let subSel = m[4].trim();
                        let candidates = [];
                        try { candidates = Array.from(document.querySelectorAll(baseTag)); } catch(e) { candidates = Array.from(document.querySelectorAll('*')); }
                        let matchingCandidates = candidates.filter(c => {
                            if (!isVisible(c) && candidates.length > 1) return false;
                            let txt = (c.innerText || c.textContent || '').trim().toLowerCase();
                            return txt.includes(matchText);
                        });
                        if (matchingCandidates.length > 0) {
                            matchingCandidates.sort((a, b) => {
                                let lenA = (a.innerText || a.textContent || '').trim().length;
                                let lenB = (b.innerText || b.textContent || '').trim().length;
                                return lenA - lenB;
                            });
                            let bestMatch = matchingCandidates[0];
                            if (subSel) {
                                try {
                                    let sub = bestMatch.querySelector(subSel);
                                    if (sub) return sub;
                                } catch(e) {}
                                return null;
                            }
                            return bestMatch;
                        }
                    }
                }

                try {
                    let cand = document.querySelector(trimmed) || deepQuery(trimmed);
                    if (cand && cand.type === 'hidden' && !trimmed.includes('hidden')) cand = null;
                    if (cand) return cand;
                } catch(e) {}

                if (trimmed.includes('#')) {
                    let cleanId = trimmed.replace(/^.*#/, '').replace(/\\/g, '').split(/[\s:\[\.]/)[0].trim();
                    if (cleanId) {
                        let cand = document.getElementById(cleanId);
                        if (!cand) {
                            try { cand = document.querySelector(`[id="${cleanId}"]`); } catch(e) {}
                        }
                        if (cand && cand.type === 'hidden' && !trimmed.includes('hidden')) cand = null;
                        if (cand) return cand;
                    }
                }
                return null;
            };
            
            // 1. Try comma-separated selectors safely
            let parts = selStr.split(',').map(s => s.trim()).filter(Boolean);
            for (let s of parts) {
                if (el) break;
                el = findByHasTextOrSelector(s);
            }
            
            // 2. Explicit numeric field identifiers: e.g. "19_10", "19-10", "15", "16"
            if (!el) {
                for (let s of parts) {
                    if (el) break;
                    let mCompound = s.match(/(\d+)[_\-](\d+)/);
                    if (mCompound && !s.includes('how_many') && !s.includes('ticket') && !s.includes('fixture') && !s.includes('slug')) {
                        let grp = mCompound[1];
                        let opt = mCompound[2];
                        try {
                            el = document.querySelector(`input[name="${grp}"][value="${opt}"], input[name="${grp}[]"][value="${opt}"], input:not([type="hidden"])[value="${opt}"][id*="${grp}"], [id="${grp}_${opt}"], [id="${grp}-${opt}"]`)
                              || document.querySelector(`input:not([type="hidden"])[value="${grp}_${opt}"]`);
                        } catch(e) {}
                        if (el) break;
                    }
                    let mExplicit = s.trim().match(/^(?:#|(?:input|select|textarea)?\[(?:name|id)=['"]?(\d+)['"]?\]|(?:dropdown|date|input|field|textbox)-(\d+)|(\d+))$/i);
                    if (mExplicit) {
                        let num = mExplicit[1] || mExplicit[2] || mExplicit[3];
                        if (num) {
                            try {
                                el = document.querySelector(`select[name="${num}"], input:not([type="hidden"])[name="${num}"], textarea[name="${num}"]`)
                                  || document.querySelector(`select[id$="${num}"], input:not([type="hidden"])[id$="${num}"], textarea[id$="${num}"]`);
                            } catch(e) {}
                            if (el) break;
                        }
                    }
                }
            }
            
            // 3. Fallback to raw selector if still not found
            if (!el) {
                el = findByHasTextOrSelector(selStr);
            }
            
            // 3.5 Semantic keyword and label-based fallbacks for bulletproof resilience
            if (!el) {
                // First Name (e.g. #givenName, #textbox-6, placeholder="First Name")
                if (lowerSel.includes('givenname') || lowerSel.includes('firstname') || lowerSel.includes('first_name') || lowerSel.includes('first name') || lowerSel.includes('textbox-6')) {
                    el = document.querySelector('#givenName, [id="givenName" i], input[name="givenName" i], input[name="6"], #textbox-6, input[placeholder*="First Name" i], input[placeholder*="First name" i], input[aria-label*="First Name" i]')
                      || Array.from(document.querySelectorAll('input:not([type="hidden"])')).find(i => {
                          if (!isVisible(i) || isRepeatEmailElem(i)) return false;
                          let lbl = i.closest('.form-group, .field, .gfield, fieldset, label, .entry-item, .attrItem')?.innerText || i.getAttribute('aria-label') || i.getAttribute('placeholder') || '';
                          return /first\s*name|given\s*name/i.test(lbl);
                      });
                }
                // Last Name (e.g. #surname, #textbox-7, placeholder="Last Name")
                else if (lowerSel.includes('surname') || lowerSel.includes('lastname') || lowerSel.includes('last_name') || lowerSel.includes('last name') || lowerSel.includes('textbox-7')) {
                    el = document.querySelector('#surname, [id="surname" i], input[name="surname" i], input[name="7"], #textbox-7, input[placeholder*="Last Name" i], input[placeholder*="Last name" i], input[placeholder*="Surname" i], input[aria-label*="Last Name" i]')
                      || Array.from(document.querySelectorAll('input:not([type="hidden"])')).find(i => {
                          if (!isVisible(i) || isRepeatEmailElem(i)) return false;
                          let lbl = i.closest('.form-group, .field, .gfield, fieldset, label, .entry-item, .attrItem')?.innerText || i.getAttribute('aria-label') || i.getAttribute('placeholder') || '';
                          return /last\s*name|surname|family\s*name/i.test(lbl);
                      });
                }
                // Email Address (Primary vs Repeat)
                else if (lowerSel.includes('email') || lowerSel.includes('textbox-2')) {
                    let isRepeat = lowerSel.includes('repeat') || lowerSel.includes('confirm') || lowerSel.includes('reenter');
                    if (isRepeat) {
                        el = document.querySelector('input[placeholder*="Repeat email" i], input[placeholder*="repeat" i], input[name*="repeat" i], input[id*="repeat" i], [slug*="repeat"] input')
                          || Array.from(document.querySelectorAll('input:not([type="hidden"])')).find(i => isVisible(i) && isRepeatEmailElem(i));
                    } else {
                        el = document.querySelector('input[placeholder="Email address" i], input[placeholder*="Email address" i]:not([placeholder*="repeat" i]), #email, [id="email" i], input[name="email" i], input[name="2"], #textbox-2, input[type="email"]')
                          || Array.from(document.querySelectorAll('input:not([type="hidden"])')).find(i => {
                              if (!isVisible(i) || isRepeatEmailElem(i)) return false;
                              let lbl = i.closest('.form-group, .field, .gfield, fieldset, label, .entry-item, .attrItem')?.innerText || i.getAttribute('aria-label') || i.getAttribute('placeholder') || '';
                              return /email/i.test(lbl) && !/repeat|confirm/i.test(lbl);
                          });
                    }
                }
                // Country Dropdown
                else if (lowerSel.includes('country') || lowerSel.includes('countryalpha2')) {
                    el = document.querySelector('#countryAlpha2, [id="countryAlpha2" i], select[id*="country" i], select[name*="country" i]')
                      || Array.from(document.querySelectorAll('select')).find(s => {
                          if (!isVisible(s)) return false;
                          let lbl = s.closest('.form-group, .field, .gfield, fieldset, label, .entry-item')?.innerText || s.getAttribute('aria-label') || '';
                          return /country/i.test(lbl);
                      });
                }
                // Password Fields
                else if (lowerSel.includes('password') || lowerSel.includes('newpassword') || lowerSel.includes('reenterpassword')) {
                    let isConfirm = lowerSel.includes('reenter') || lowerSel.includes('confirm') || lowerSel.includes('repeat');
                    if (isConfirm) {
                        el = document.querySelector('#reenterPassword, [id="reenterPassword" i], input[name*="reenter" i], input[placeholder*="Confirm" i], input[placeholder*="Re-enter" i]')
                          || Array.from(document.querySelectorAll('input[type="password"]'))[1];
                    } else {
                        el = document.querySelector('#newPassword, [id="newPassword" i], input[name="newPassword" i], input[name="password" i], input[placeholder*="New password" i], input[placeholder*="Password" i]')
                          || Array.from(document.querySelectorAll('input[type="password"]'))[0];
                    }
                }
                // Phone / Mobile Number
                else if (lowerSel.includes('phone') || lowerSel.includes('mobile') || lowerSel.includes('53') || lowerSel.includes('tel')) {
                    el = document.querySelector('input[type="tel"], #textbox-53, input[name="53"], input[id*="phone" i], input[name*="phone" i], input[id*="mobile" i], input[name*="mobile" i], input[placeholder*="phone" i], input[placeholder*="mobile" i], input[placeholder*="7400"]')
                      || Array.from(document.querySelectorAll('input:not([type="hidden"])')).find(i => {
                          if (!isVisible(i) || isRepeatEmailElem(i)) return false;
                          let lbl = i.closest('.form-group, .field, .gfield, fieldset, label')?.innerText || i.getAttribute('aria-label') || '';
                          return /phone|mobile/i.test(lbl);
                      });
                }
                // Address Line 1 / Street
                else if (lowerSel.includes('address') || lowerSel.includes('street') || lowerSel.includes('11')) {
                    el = document.querySelector('#textbox-11, input[name="11"], input[id*="street" i], input[name*="street" i], input[id*="address" i], input[name*="address" i], input[placeholder*="street" i], input[placeholder*="address" i]')
                      || Array.from(document.querySelectorAll('input:not([type="hidden"])')).find(i => {
                          if (!isVisible(i) || isRepeatEmailElem(i)) return false;
                          let lbl = i.closest('.form-group, .field, .gfield, fieldset, label')?.innerText || i.getAttribute('aria-label') || '';
                          return /address|street/i.test(lbl);
                      });
                }
                // Postcode / Zip
                else if (lowerSel.includes('postcode') || lowerSel.includes('zip') || lowerSel.includes('28')) {
                    el = document.querySelector('#textbox-28, input[name="28"], input[id*="zip" i], input[name*="zip" i], input[id*="postcode" i], input[name*="postcode" i], input[placeholder*="zip" i], input[placeholder*="postcode" i]')
                      || Array.from(document.querySelectorAll('input:not([type="hidden"])')).find(i => {
                          if (!isVisible(i) || isRepeatEmailElem(i)) return false;
                          let lbl = i.closest('.form-group, .field, .gfield, fieldset, label')?.innerText || i.getAttribute('aria-label') || '';
                          return /postcode|zip\s*code|postal/i.test(lbl);
                      });
                }
                // City
                else if (lowerSel.includes('city') || lowerSel.includes('town')) {
                    el = document.querySelector('input[id*="city" i], input[name*="city" i], input[placeholder*="city" i], [slug="city"] input')
                      || Array.from(document.querySelectorAll('input:not([type="hidden"])')).find(i => {
                          if (!isVisible(i) || isRepeatEmailElem(i)) return false;
                          let lbl = i.closest('.form-group, .field, .gfield, fieldset, label, [slug], div')?.innerText || i.getAttribute('placeholder') || '';
                          return /city|town/i.test(lbl);
                      });
                }
                // Accessible Seating (Dropdown: NO)
                else if (lowerSel.includes('accessible')) {
                    el = document.querySelector('[slug*="accessible"] select, [slug*="accessible"] input, select[name*="accessible" i], [slug="do_you_require_accessible_seating"] select')
                      || Array.from(document.querySelectorAll('select, div[role="combobox"]')).find(s => {
                          if (!isVisible(s)) return false;
                          let lbl = s.closest('.form-group, .field, .gfield, fieldset, label, [slug], div')?.innerText || '';
                          return /accessible/i.test(lbl);
                      });
                }
                // Host Nation Citizen (Dropdown: NO)
                else if (lowerSel.includes('host_nation') || lowerSel.includes('host nation')) {
                    el = document.querySelector('[slug*="host_nation"] select, [slug*="host_nation"] input, select[name*="host_nation" i], [slug="host_nation_citizen"] select')
                      || Array.from(document.querySelectorAll('select, div[role="combobox"]')).find(s => {
                          if (!isVisible(s)) return false;
                          let lbl = s.closest('.form-group, .field, .gfield, fieldset, label, [slug], div')?.innerText || '';
                          return /host\s*nation/i.test(lbl);
                      });
                }
                // Passport Number
                else if (lowerSel.includes('passport')) {
                    el = document.querySelector('[slug*="passport"] input, [slug="passport_number"] input, input[name*="passport" i], input[placeholder*="passport" i]')
                      || Array.from(document.querySelectorAll('input:not([type="hidden"])')).find(i => {
                          if (!isVisible(i) || isRepeatEmailElem(i)) return false;
                          let lbl = i.closest('.form-group, .field, .gfield, fieldset, label, [slug], div')?.innerText || i.getAttribute('placeholder') || '';
                          return /passport/i.test(lbl);
                      });
                }
                // How Many Tickets Would You Like To Purchase (Dropdown / Combobox / Input: 4)
                else if (lowerSel.includes('how_many_tickets') || (lowerSel.includes('ticket') && (lowerSel.includes('purchase') || lowerSel.includes('many') || lowerSel.includes('select') || /^\d+$/.test(valStr.trim())))) {
                    el = document.querySelector('[slug*="how_many_tickets"] select, [slug*="how_many_tickets"] input, select[name*="how_many_tickets" i], [slug*="tickets"] select, [slug*="tickets"] input, select[name*="ticket" i], input[name*="ticket" i]')
                      || Array.from(document.querySelectorAll('select, input:not([type="hidden"]), div[role="combobox"]')).find(s => {
                          if (!isVisible(s) || isEmailElem(s) || isRepeatEmailElem(s)) return false;
                          let lbl = s.closest('.form-group, .field, .gfield, fieldset, label, [slug], div')?.innerText || s.getAttribute('aria-label') || '';
                          return /how\s*many\s*tickets/i.test(lbl);
                      })
                      || Array.from(document.querySelectorAll('select, div[role="combobox"]')).find(s => {
                          if (!isVisible(s) || isEmailElem(s) || isRepeatEmailElem(s)) return false;
                          let lbl = s.closest('.form-group, .field, .gfield, fieldset, label, [slug], div')?.innerText || '';
                          return /ticket/i.test(lbl);
                      });
                }
                // Terms & Conditions / Consent
                else if (lowerSel.includes('terms') || lowerSel.includes('privacy') || lowerSel.includes('consent') || lowerSel.includes('47')) {
                    el = document.querySelector('[slug*="terms"] input[type="checkbox"], input[type="checkbox"][id*="terms" i], input[type="checkbox"][name*="terms" i], input[name="47"], [id="consent-47"]')
                      || Array.from(document.querySelectorAll('input[type="checkbox"]')).find(c => {
                          if (!isVisible(c)) return false;
                          let lbl = c.closest('label, .form-group, .field, fieldset, [slug], div')?.innerText || c.getAttribute('aria-label') || '';
                          return /terms|condition|privacy|agree|consent|updates/i.test(lbl);
                      });
                }
                // Submit / Proceed / Reserve / Confirm Button
                else if (lowerSel.includes('reserve') || lowerSel.includes('proceed') || lowerSel.includes('confirm') || lowerSel.includes('submit') || lowerSel.includes('checkout')) {
                    el = document.querySelector('button.accent-bg, button[type="submit"], input[type="submit"], input[value="SUBMIT"]')
                      || Array.from(document.querySelectorAll('button, input[type="button"], a[role="button"], [role="button"]')).find(b => isVisible(b) && /reserve|proceed|confirm|submit|checkout/i.test(b.innerText || b.value || b.getAttribute('aria-label') || ''));
                }
                // Venue Card / Link (Boland Park, Centurion, Kingsmead, Mangaung Oval, Newlands, St George's Park, Wanderers)
                else if (['boland', 'buffalo', 'centurion', 'kingsmead', 'mangaung', 'newlands', 'st george', "george's", 'wanderers'].some(v => lowerSel.includes(v))) {
                    let venueKeys = ['boland', 'buffalo', 'centurion', 'kingsmead', 'mangaung', 'newlands', 'st george', "george's", 'wanderers'];
                    let matchedKey = venueKeys.find(v => lowerSel.includes(v));
                    if (matchedKey) {
                        let cands = Array.from(document.querySelectorAll('a, button, [role="button"], div, article, h2, h3, h4, span')).filter(c => {
                            if (!isVisible(c)) return false;
                            let txt = (c.innerText || c.textContent || '').toLowerCase();
                            return txt.includes(matchedKey);
                        });
                        if (cands.length > 0) {
                            cands.sort((a, b) => (a.innerText || a.textContent || '').trim().length - (b.innerText || b.textContent || '').trim().length);
                            el = cands[0];
                        }
                    }
                }
                // Fixture Add Button (Matches fixtures by date, teams, or Final / Semi Final)
                else if (lowerSel.includes('add') || lowerSel.includes('2027') || lowerSel.includes('vs') || lowerSel.includes('semi final') || lowerSel.includes('final')) {
                    let dateMatch = lowerSel.match(/(\d{1,2}\s+(?:jan|feb|mar|apr|may|jun|jul|aug|sep|oct|nov|dec)\s+\d{4})/i)
                                 || lowerSel.match(/(\d{1,2}\s+(?:jan|feb|mar|apr|may|jun|jul|aug|sep|oct|nov|dec))/i);
                    let targetDate = dateMatch ? dateMatch[1].toLowerCase() : '';
                    let isFinal = lowerSel.includes('semi final') || lowerSel.includes('final');
                    let cands = Array.from(document.querySelectorAll('button, [role="button"], a, input[type="button"]')).filter(b => isVisible(b));
                    
                    if (targetDate) {
                        el = cands.find(b => {
                            let al = (b.getAttribute('aria-label') || '').toLowerCase();
                            let t = (b.innerText || b.textContent || '').toLowerCase();
                            let altD = targetDate.replace(/^0/, '');
                            return al.includes(targetDate) || t.includes(targetDate) || al.includes(altD) || t.includes(altD);
                        });
                    }
                    if (!el && isFinal) {
                        let finalTerm = lowerSel.includes('semi final') ? 'semi final' : 'final';
                        el = cands.find(b => {
                            let al = (b.getAttribute('aria-label') || '').toLowerCase();
                            let t = (b.innerText || b.textContent || '').toLowerCase();
                            return al.includes(finalTerm) || t.includes(finalTerm);
                        });
                    }
                    if (!el && (targetDate || isFinal)) {
                        let searchKey = targetDate || (lowerSel.includes('semi final') ? 'semi final' : 'final');
                        let containers = Array.from(document.querySelectorAll('.fixture, .match, .event, .row, .card, div, tr, li')).filter(c => {
                            if (!isVisible(c)) return false;
                            let txt = (c.innerText || c.textContent || '').toLowerCase();
                            let altKey = searchKey.replace(/^0/, '');
                            return txt.includes(searchKey) || (altKey && txt.includes(altKey));
                        });
                        if (containers.length > 0) {
                            containers.sort((a, b) => (a.innerText || a.textContent || '').trim().length - (b.innerText || b.textContent || '').trim().length);
                            let smallestContainer = containers[0];
                            let btn = smallestContainer.querySelector('button, [role="button"], .add, [aria-label*="Add"], [aria-label*="+"]');
                            if (btn) el = btn;
                        }
                    }
                }
                // Back to Categories / Back Button
                else if (lowerSel.includes('back to categories') || (lowerSel.includes('back') && !lowerSel.includes('background') && !lowerSel.includes('feedback') && !lowerSel.includes('fallback'))) {
                    el = Array.from(document.querySelectorAll('button, a, [role="button"], span')).find(b => {
                        if (!isVisible(b)) return false;
                        let t = (b.innerText || b.textContent || b.getAttribute('aria-label') || '').toLowerCase().trim();
                        return t.includes('back to categories') || /^back\b/i.test(t) || /\bback$/i.test(t) || t === 'back' || b.getAttribute('aria-label') === 'Back';
                    });
                }
                // Region Selection ("SOUTH AFRICA")
                else if (lowerSel.includes('south africa') || lowerSel.includes('region')) {
                    el = Array.from(document.querySelectorAll('button, [role="tab"], a, [role="button"], div')).find(b => {
                        if (!isVisible(b)) return false;
                        let t = (b.innerText || b.textContent || b.getAttribute('aria-label') || '').toLowerCase();
                        return t.includes('south africa');
                    });
                }
                // Gender
                else if (lowerSel.includes('gender') || ['male', 'female', 'woman', 'man'].includes(lowerVal)) {
                    el = document.querySelector('select[name="16"], [id="dropdown-16"], select[id*="gender" i]')
                      || Array.from(document.querySelectorAll('select')).find(s => {
                          if (!isVisible(s)) return false;
                          let lbl = s.closest('.form-group, .field, .gfield, fieldset, label')?.innerText || s.getAttribute('aria-label') || '';
                          return /gender/i.test(lbl);
                      });
                } else if (lowerSel.includes('date') || lowerSel.includes('dob') || lowerSel.includes('15') || (lowerVal && /^\d{1,4}[\/\-]\d{1,2}[\/\-]\d{1,4}$/.test(lowerVal))) {
                    el = document.querySelector('input[type="date"], input[name="15"], [id="date-15"]')
                      || Array.from(document.querySelectorAll('input:not([type="hidden"])')).find(i => {
                          if (!isVisible(i) || isRepeatEmailElem(i)) return false;
                          let lbl = i.closest('.form-group, .field, .gfield, fieldset, label')?.innerText || i.getAttribute('aria-label') || '';
                          return /date of birth|dob/i.test(lbl);
                      });
                } else if (lowerSel.includes('19_') || lowerSel.includes('match') || lowerSel.includes('match day') || /day\s*\d/i.test(lowerSel)) {
                    let dayNumMatch = lowerSel.match(/day\s*(\d)/i) || lowerSel.match(/19_(\d+)/);
                    let dayNum = dayNumMatch ? dayNumMatch[1] : '';
                    let dayMap = { '1': '10', '2': '11', '3': '12', '4': '13', '5': '15', '8': '8', '10': '10', '11': '11', '12': '12', '13': '13', '15': '15' };
                    let targetVal = dayMap[dayNum] || dayNum;
                    if (targetVal) {
                        el = document.querySelector(`input[name="19"][value="${targetVal}"], [id="19_${targetVal}"]`);
                    }
                } else if (lowerSel.includes('38') || lowerSel.includes('hospitality')) {
                    el = document.querySelector('select[name="38"], [id="dropdown-38"]')
                      || Array.from(document.querySelectorAll('select')).find(s => {
                          if (!isVisible(s)) return false;
                          let lbl = s.closest('.form-group, .field, .gfield, fieldset, label')?.innerText || s.getAttribute('aria-label') || '';
                          return /hospitality/i.test(lbl);
                      });
                } else if (lowerSel.includes('51') || lowerSel.includes('hundred')) {
                    el = document.querySelector('select[name="51"], [id="dropdown-51"]')
                      || Array.from(document.querySelectorAll('select')).find(s => {
                          if (!isVisible(s)) return false;
                          let lbl = s.closest('.form-group, .field, .gfield, fieldset, label')?.innerText || s.getAttribute('aria-label') || '';
                          return /hundred/i.test(lbl);
                      });
                }
            }
            
            // Strict Repeat Email Guard: Discard repeat email element if selector is not requesting repeat email
            if (el && isRepeatEmailElem(el)) {
                if (!lowerSel.includes('repeat') && !lowerSel.includes('reenter') && !lowerSel.includes('confirm')) {
                    el = null;
                }
            }

            // Strict Non-Email Guard: Never fill any email field if selector is not requesting email
            if (el && isEmailElem(el)) {
                if (!lowerSel.includes('email') && !lowerSel.includes('textbox-2')) {
                    el = null;
                }
            }

            if (!el) return false;
            
            // 4. Container Unwrapping & Verification:
            let rawTag = (el.tagName || '').toLowerCase();
            if (rawTag === 'sl-input' && el.shadowRoot) {
                let innerInput = el.shadowRoot.querySelector('input:not([type="hidden"]), textarea');
                if (innerInput) {
                    el = innerInput;
                    rawTag = (el.tagName || '').toLowerCase();
                }
            }
            // Vuetify active dropdown menu option picker (.v-menu__content.menuable__content__active)
            if (el.classList && (el.classList.contains('v-menu__content') || el.getAttribute('role') === 'listbox') && valStr) {
                // If multiple Vuetify menus are in the DOM, pick the last visible active one
                let allMenus = Array.from(document.querySelectorAll('.v-menu__content.menuable__content__active, [role="listbox"]')).filter(m => isVisible(m));
                let activeMenu = allMenus.length > 0 ? allMenus[allMenus.length - 1] : el;
                let want = String(valStr).trim().toLowerCase();
                let wantNum = /^\d+$/.test(want) ? parseInt(want, 10) : NaN;
                // Prioritize .v-list__tile / .v-list-item / [role="option"] (which hold Vue @click handlers) over outer [role="listitem"] wrappers
                let primaryItems = Array.from(activeMenu.querySelectorAll('.v-list__tile, .v-list-item, [role="option"]')).filter(it => {
                    let t = (it.innerText || it.textContent || '').trim();
                    return t.length > 0 && t.length < 80 && isVisible(it);
                });
                let items = primaryItems.length > 0 ? primaryItems : Array.from(activeMenu.querySelectorAll('[role="listitem"], a, div')).filter(it => {
                    let t = (it.innerText || it.textContent || '').trim();
                    return t.length > 0 && t.length < 80 && isVisible(it);
                });
                let match = items.find(it => {
                    let t = (it.innerText || it.textContent || '').trim().toLowerCase();
                    if (t === want) return true;
                    if (!isNaN(wantNum) && /^\d+$/.test(t) && parseInt(t, 10) === wantNum) return true;
                    return false;
                }) || items.find(it => {
                    let t = (it.innerText || it.textContent || '').trim().toLowerCase();
                    return t.includes(want);
                });
                if (match) {
                    try { match.scrollIntoView({ behavior: 'instant', block: 'nearest' }); } catch(e) {}
                    try { match.click(); } catch(e) {}
                    return true;
                }
                return false;
            }
            let isClickAction = (valStr === null || valStr === undefined || valStr === '');
            if (rawTag !== 'select' && rawTag !== 'sl-select' && rawTag !== 'input' && rawTag !== 'textarea') {
                let isDropdownHint = lowerSel.includes('dropdown') || lowerSel.includes('select') ||
                                     ['male', 'female', 'yes', 'no', 'true', 'false'].includes(lowerVal.trim());
                let childSelect = el.querySelector('select');
                let childCheck = el.querySelector('input[type="checkbox"], input[type="radio"]');
                let childInput = Array.from(el.querySelectorAll('input:not([type="hidden"]), textarea')).find(i => {
                    if (isRepeatEmailElem(i) && !lowerSel.includes('repeat') && !lowerSel.includes('confirm') && !lowerSel.includes('reenter')) return false;
                    if (isEmailElem(i) && !lowerSel.includes('email') && !lowerSel.includes('textbox-2')) return false;
                    return true;
                });
                
                if (isDropdownHint && childSelect) {
                    el = childSelect;
                } else if (childCheck) {
                    el = childCheck;
                } else if (childSelect) {
                    el = childSelect;
                } else if (childInput) {
                    el = childInput;
                } else if (!isClickAction && rawTag !== 'button' && !el.getAttribute('role')?.includes('button') && rawTag !== 'a') {
                    // Non-form container without any interactive child form element is NOT a valid match for text/dropdown input!
                    return false;
                }
            }

            try { el.scrollIntoView({ behavior: 'instant', block: 'center' }); } catch(e) {}
            try { el.focus(); } catch(e) {}
            
            let tag = (el.tagName || '').toLowerCase();
            let type = (el.type || '').toLowerCase();
            
            // 5. Checkbox / Radio Handling (Bulletproof: never uncheck when checking)
            if (type === 'checkbox' || type === 'radio') {
                let target = el;
                if (type === 'radio' && valStr && valStr.trim() !== '') {
                    let want = valStr.trim().toLowerCase();
                    let group = el.name
                        ? Array.from(document.querySelectorAll('input[type="radio"]')).filter(r => r.name === el.name)
                        : [el];
                    const _getRadioLabel = (r) => {
                        let lbl = '';
                        if (r.id) {
                            try {
                                let l = document.querySelector('label[for="' + CSS.escape(r.id) + '"]');
                                if (l) lbl = l.innerText || l.textContent || '';
                            } catch(e) {}
                        }
                        if (!lbl && r.closest('label')) lbl = r.closest('label').innerText || '';
                        if (!lbl && r.nextSibling && r.nextSibling.textContent) lbl = r.nextSibling.textContent;
                        if (!lbl && r.parentElement) lbl = r.parentElement.innerText || '';
                        return (lbl || '').trim().toLowerCase();
                    };
                    let match = group.find(r => {
                        let rv = (r.value || '').trim().toLowerCase();
                        let rl = _getRadioLabel(r);
                        return rv === want || rl === want || (want === 'male' && (rv === 'm' || rl === 'm')) || (want === 'female' && (rv === 'f' || rl === 'f'));
                    }) || group.find(r => {
                        let rv = (r.value || '').trim().toLowerCase();
                        let rl = _getRadioLabel(r);
                        let rid = (r.id || '').trim().toLowerCase();
                        return rv.includes(want) || rl.includes(want) || rid.includes(want);
                    });
                    if (match) target = match;
                }
                if (!target.checked) {
                    target.click();
                }
                target.checked = true;
                target.dispatchEvent(new Event('mousedown', { bubbles: true, composed: true }));
                target.dispatchEvent(new Event('mouseup', { bubbles: true, composed: true }));
                target.dispatchEvent(new Event('input', { bubbles: true, composed: true }));
                target.dispatchEvent(new Event('change', { bubbles: true, composed: true }));
                let parentLabel = target.closest('label');
                if (parentLabel && parentLabel !== target) {
                    try { parentLabel.dispatchEvent(new Event('click', { bubbles: true, composed: true })); } catch(e) {}
                }
                try {
                    if (window.jQuery) window.jQuery(target).prop('checked', true).trigger('change');
                    else if (window.$) window.$(target).prop('checked', true).trigger('change');
                } catch(e) {}
                return true;
            }
            
            // 6. Select / Dropdown Handling
            if (valStr !== null && valStr !== undefined && valStr !== '') {
                if (tag === 'sl-select') {
                    let sVal = String(valStr).trim().toLowerCase();
                    let slOpts = Array.from(el.querySelectorAll('sl-option'));
                    let targetSlOpt = slOpts.find(o =>
                        (o.value || '').trim().toLowerCase() === sVal ||
                        (o.textContent || '').trim().toLowerCase() === sVal
                    ) || slOpts.find(o => (o.textContent || '').trim().toLowerCase().includes(sVal));
                    if (targetSlOpt) {
                        el.value = targetSlOpt.value || targetSlOpt.getAttribute('value') || String(valStr).trim();
                        try { targetSlOpt.click(); } catch(e) {}
                        el.dispatchEvent(new Event('sl-input', { bubbles: true, composed: true }));
                        el.dispatchEvent(new Event('sl-change', { bubbles: true, composed: true }));
                        el.dispatchEvent(new Event('input', { bubbles: true, composed: true }));
                        el.dispatchEvent(new Event('change', { bubbles: true, composed: true }));
                        return true;
                    }
                    return false;
                }
                if (tag === 'select') {
                    let opts = Array.from(el.options);
                    let rawText = String(valStr).trim();
                    let lowerText = rawText.toLowerCase();
                    let targetOpt = null;
                    
                    // Boolean logic (No / Yes)
                    if (lowerText === 'no' || lowerText === 'false' || lowerText === '0') {
                        targetOpt = opts.find(o => {
                            let t = (o.text || '').trim().toLowerCase();
                            let v = (o.value || '').trim().toLowerCase();
                            return t === 'no' || v === 'no' || v === '0' || v === 'false' || /^no\b/i.test(t);
                        }) || (opts.length >= 3 ? opts[2] : (opts.length > 1 ? opts[1] : null));
                    } else if (lowerText === 'yes' || lowerText === 'true' || lowerText === '1') {
                        targetOpt = opts.find(o => {
                            let t = (o.text || '').trim().toLowerCase();
                            let v = (o.value || '').trim().toLowerCase();
                            return t === 'yes' || v === 'yes' || v === '1' || v === 'true' || /^yes\b/i.test(t);
                        }) || (opts.length > 1 ? opts[1] : null);
                    }
                    // Gender logic (Strict separation: Male vs Female)
                    else if (lowerText === 'male' || lowerText === 'm' || lowerText === 'man') {
                        targetOpt = opts.find(o => {
                            let t = (o.text || '').trim().toLowerCase();
                            let v = (o.value || '').trim().toLowerCase();
                            return (t === 'male' || v === 'male' || v === 'm' || t === 'man') ||
                                   (/\bmale\b/i.test(t) && !/\bfemale\b/i.test(t));
                        });
                        if (!targetOpt) {
                            targetOpt = opts.find(o => {
                                let t = (o.text || '').trim().toLowerCase();
                                return t.startsWith('male') && !t.includes('female');
                            });
                        }
                    } else if (lowerText === 'female' || lowerText === 'f' || lowerText === 'woman') {
                        targetOpt = opts.find(o => {
                            let t = (o.text || '').trim().toLowerCase();
                            let v = (o.value || '').trim().toLowerCase();
                            return t === 'female' || v === 'female' || v === 'f' || t === 'woman' || /\bfemale\b/i.test(t);
                        });
                        if (!targetOpt) {
                            targetOpt = opts.find(o => (o.text || '').trim().toLowerCase().startsWith('female'));
                        }
                    }
                    // Country logic (Strict resolution for UK / GB / United Kingdom vs Ukraine)
                    else if (lowerText === 'uk' || lowerText === 'gb' || lowerText === 'united kingdom' || lowerText === 'great britain' || lowerText === 'england' || lowerSel.includes('country') || lowerSel.includes('countryalpha2')) {
                        targetOpt = opts.find(o => {
                            let t = (o.text || '').trim().toLowerCase();
                            let v = (o.value || '').trim().toLowerCase();
                            if (t.includes('ukrain') || v === 'ua' || v === 'ukr') return false;
                            return v === 'gb' || t === 'united kingdom' || t === 'great britain' ||
                                   /\bunited\s*kingdom\b/i.test(t) || /\bgreat\s*britain\b/i.test(t);
                        });
                        if (!targetOpt) {
                            targetOpt = opts.find(o => {
                                let t = (o.text || '').trim().toLowerCase();
                                let v = (o.value || '').trim().toLowerCase();
                                if (t.includes('ukrain') || v === 'ua' || v === 'ukr') return false;
                                return v === 'uk' || v === 'gbr' || /united\s*kingdom|great\s*britain/i.test(t);
                            });
                        }
                        if (!targetOpt) {
                            targetOpt = opts.find(o => (o.value || '').toUpperCase() === 'GB');
                        }
                    }
                    // Month Dropdown logic
                    else if (lowerSel.includes('month') || lowerSel.includes('birthdatemonth')) {
                        let months = ['january', 'february', 'march', 'april', 'may', 'june', 'july', 'august', 'september', 'october', 'november', 'december'];
                        let mNum = parseInt(lowerText);
                        let mName = '';
                        if (!isNaN(mNum) && mNum >= 1 && mNum <= 12) {
                            mName = months[mNum - 1];
                        } else {
                            let foundIdx = months.findIndex(m => m.startsWith(lowerText.substring(0, 3)));
                            if (foundIdx >= 0) {
                                mNum = foundIdx + 1;
                                mName = months[foundIdx];
                            }
                        }
                        targetOpt = opts.find(o => {
                            let ov = parseInt(o.value);
                            let ot = (o.text || '').toLowerCase().trim();
                            if (mNum && (ov === mNum || ot === mName || ot.startsWith(mName.substring(0, 3)))) return true;
                            return (ot === lowerText || o.value === lowerText) && o.value !== '0' && ot !== 'month';
                        });
                        if (!targetOpt && opts.length > 1) {
                            targetOpt = opts.find(o => o.value !== '0' && o.text.toLowerCase() !== 'month');
                        }
                    }
                    // Day Dropdown logic
                    else if (lowerSel.includes('day') || lowerSel.includes('birthdateday')) {
                        let dNum = parseInt(lowerText);
                        targetOpt = opts.find(o => {
                            let ov = parseInt(o.value);
                            let ot = parseInt(o.text);
                            if (!isNaN(dNum)) {
                                return (ov === dNum || ot === dNum) && o.value !== '0';
                            }
                            return (o.text || '').toLowerCase().trim() === lowerText && o.value !== '0';
                        });
                        if (!targetOpt && opts.length > 1) {
                            targetOpt = opts.find(o => o.value !== '0' && o.text.toLowerCase() !== 'day');
                        }
                    }
                    // General option matching
                    else {
                        targetOpt = opts.find(o => (o.text || '').trim().toLowerCase() === lowerText || (o.value || '').trim().toLowerCase() === lowerText);
                        if (!targetOpt) {
                            targetOpt = opts.find(o => {
                                let t = (o.text || '').trim().toLowerCase();
                                if (['uk', 'gb', 'united kingdom', 'great britain'].includes(lowerText) && (t.includes('ukrain') || t.startsWith('ukrain'))) return false;
                                return t.startsWith(lowerText);
                            });
                        }
                        if (!targetOpt && lowerText.length > 1) {
                            targetOpt = opts.find(o => {
                                let t = (o.text || '').trim().toLowerCase();
                                if (['uk', 'gb', 'united kingdom', 'great britain'].includes(lowerText) && (t.includes('ukrain') || t.startsWith('ukrain'))) return false;
                                return t !== '' && (t.includes(lowerText) || lowerText.includes(t));
                            });
                        }
                        if (!targetOpt && lowerText !== '' && opts.length > 1 && !lowerSel.includes('country') && !lowerSel.includes('countryalpha2')) {
                            targetOpt = opts[1];
                        }
                    }
                    
                    if (targetOpt) {
                        let selectSetter = Object.getOwnPropertyDescriptor(window.HTMLSelectElement.prototype, 'value')?.set;
                        if (selectSetter) selectSetter.call(el, targetOpt.value);
                        else el.value = targetOpt.value;
                        targetOpt.selected = true;
                        el.selectedIndex = targetOpt.index;
                        for (let o of opts) {
                            o.selected = (o === targetOpt);
                        }
                    } else {
                        let selectSetter = Object.getOwnPropertyDescriptor(window.HTMLSelectElement.prototype, 'value')?.set;
                        if (selectSetter) {
                            try { selectSetter.call(el, rawText); } catch(e) { el.value = rawText; }
                        } else {
                            el.value = rawText;
                        }
                    }
                    if (el._valueTracker) el._valueTracker.setValue('');
                    el.dispatchEvent(new Event('mousedown', { bubbles: true, composed: true }));
                    el.dispatchEvent(new Event('mouseup', { bubbles: true, composed: true }));
                    el.dispatchEvent(new Event('click', { bubbles: true, composed: true }));
                    el.dispatchEvent(new Event('input', { bubbles: true, composed: true }));
                    el.dispatchEvent(new Event('change', { bubbles: true, composed: true }));
                    el.dispatchEvent(new Event('blur', { bubbles: false, composed: true }));
                    try {
                        if (window.jQuery) window.jQuery(el).val(el.value).trigger('change');
                        else if (window.$) window.$(el).val(el.value).trigger('change');
                    } catch(e) {}
                    return true;
                }
                
                // 7. Date Handling (Automatic conversion to ISO-8601 YYYY-MM-DD for native type="date" inputs)
                else if (type === 'date' || (((el.id && el.id.toLowerCase().includes('date')) || (el.name && el.name.toLowerCase().includes('date')) || (el.placeholder || '').toLowerCase().includes('yyyy')) && !(el.placeholder || '').toLowerCase().includes('dd/mm/yyyy'))) {
                    let sVal = String(valStr).trim();
                    let parts = sVal.split(/[\/\-\.]/);
                    let isoDate = sVal;
                    if (parts.length === 3) {
                        if (parts[0].length === 4) {
                            isoDate = `${parts[0]}-${parts[1].padStart(2, '0')}-${parts[2].padStart(2, '0')}`;
                        } else if (parts[2].length === 4) {
                            let p0 = parseInt(parts[0], 10);
                            let p1 = parseInt(parts[1], 10);
                            let month = p0, day = p1;
                            if (p0 > 12 && p1 <= 12) {
                                day = p0;
                                month = p1;
                            }
                            isoDate = `${parts[2]}-${String(month).padStart(2, '0')}-${String(day).padStart(2, '0')}`;
                        }
                    }
                    let setter = Object.getOwnPropertyDescriptor(window.HTMLInputElement.prototype, 'value')?.set;
                    if (setter) setter.call(el, isoDate);
                    else el.value = isoDate;
                    try {
                        let d = new Date(isoDate);
                        if (!isNaN(d.getTime())) el.valueAsDate = d;
                    } catch(e) {}
                    el.dispatchEvent(new Event('input', { bubbles: true, composed: true }));
                    el.dispatchEvent(new Event('change', { bubbles: true, composed: true }));
                    el.dispatchEvent(new Event('blur', { bubbles: false, composed: true }));
                    try {
                        if (window.jQuery) window.jQuery(el).val(isoDate).trigger('change');
                        else if (window.$) window.$(el).val(isoDate).trigger('change');
                    } catch(e) {}
                    return true;
                }
                
                // 8. Custom dropdown or Text Input / Textarea Handling
                else {
                    let customOpts = Array.from(el.querySelectorAll('[role="option"], li, .dropdown-item, .option'));
                    if (customOpts.length > 0) {
                        let lowerVal = String(valStr).trim().toLowerCase();
                        let matchOpt = customOpts.find(o => (o.textContent || '').trim().toLowerCase() === lowerVal);
                        if (matchOpt) {
                            matchOpt.click();
                            return true;
                        }
                    }
                    
                    el.click();
                    let sVal = String(valStr);
                    if ((type === 'tel' || (el.className || '').includes('iti__tel-input') || (el.placeholder || '').includes('7400') || selStr.includes('textbox-2')) && /^[7]\d{9}$/.test(sVal.replace(/\D/g, ''))) {
                        sVal = '0' + sVal.replace(/\D/g, '');
                    }
                    // Sanitize name inputs (strip apostrophes or quotes that cause Azure AD B2C / directory validation rejections)
                    let lowerIdName = ((el.id || '') + ' ' + (el.name || '') + ' ' + (el.placeholder || '') + ' ' + selStr).toLowerCase();
                    if (/givenname|firstname|first_name|surname|lastname|last_name/.test(lowerIdName)) {
                        sVal = sVal.replace(/['"`]/g, '');
                    }
                    if (tag === 'input' && el.maxLength === 1 && sVal.length > 1) {
                        let allBoxes = Array.from(document.querySelectorAll('input[maxlength="1"]:not([type="hidden"])')).filter(isVisible);
                        let startIdx = allBoxes.indexOf(el);
                        if (startIdx >= 0 && allBoxes.length >= startIdx + sVal.length) {
                            let inpSetter = Object.getOwnPropertyDescriptor(window.HTMLInputElement.prototype, 'value')?.set;
                            for (let k = 0; k < sVal.length; k++) {
                                let box = allBoxes[startIdx + k];
                                if (inpSetter) inpSetter.call(box, sVal[k]);
                                else box.value = sVal[k];
                                box.dispatchEvent(new Event('input', { bubbles: true, composed: true }));
                                box.dispatchEvent(new Event('change', { bubbles: true, composed: true }));
                            }
                            return true;
                        }
                    }
                    let setter = null;
                    if (tag === 'input') {
                        setter = Object.getOwnPropertyDescriptor(window.HTMLInputElement.prototype, 'value')?.set;
                    } else if (tag === 'textarea') {
                        setter = Object.getOwnPropertyDescriptor(window.HTMLTextAreaElement.prototype, 'value')?.set;
                    }
                    if (setter) {
                        setter.call(el, sVal);
                    } else {
                        el.value = sVal;
                    }
                    if (el._valueTracker) el._valueTracker.setValue('');
                    try {
                        el.dispatchEvent(new InputEvent('input', { bubbles: true, cancelable: true, composed: true, inputType: 'insertText', data: sVal }));
                    } catch(e) {}
                    el.dispatchEvent(new Event('input', { bubbles: true, composed: true }));
                    el.dispatchEvent(new Event('change', { bubbles: true, composed: true }));
                    el.dispatchEvent(new Event('blur', { bubbles: false, composed: true }));
                    if (el.value !== sVal) {
                        el.value = sVal;
                        el.dispatchEvent(new Event('input', { bubbles: true, composed: true }));
                        el.dispatchEvent(new Event('change', { bubbles: true, composed: true }));
                    }
                    try {
                        if (window.jQuery) window.jQuery(el).val(sVal).trigger('change');
                        else if (window.$) window.$(el).val(sVal).trigger('change');
                    } catch(e) {}
                }
            } else {
                let clickTarget = el.closest('button, a, [role="button"], [role="tab"], .btn, [onclick]') || el;
                try { clickTarget.scrollIntoView({ behavior: 'instant', block: 'center' }); } catch(e) {}
                clickTarget.dispatchEvent(new Event('mouseenter', { bubbles: true, composed: true }));
                clickTarget.dispatchEvent(new MouseEvent('mouseover', { bubbles: true, composed: true }));
                clickTarget.dispatchEvent(new MouseEvent('mousedown', { bubbles: true, composed: true, buttons: 1 }));
                clickTarget.dispatchEvent(new MouseEvent('mouseup', { bubbles: true, composed: true, buttons: 1 }));
                clickTarget.click();
                if (clickTarget !== el) {
                    try { el.click(); } catch(e) {}
                }
                if (el.form && (el.type === 'submit' || (el.className || '').includes('submit') || (el.value || '').toLowerCase().includes('submit'))) {
                    try { el.form.requestSubmit(); } catch(e) { try { el.form.submit(); } catch(err) {} }
                }
            }
            return true;
    """
    return js_tpl.replace("__SEL_JS_EVAL__", sel_js_eval).replace("__VAL_JS_EVAL__", val_js_eval)

class CDPSpatialBridge:
    """
    Connects to a running NST browser via Chrome DevTools Protocol (CDP) WebSocket.
    Acts as a DOM Inspector to find exact physical screen coordinates of elements,
    so the macro can physically click them without synthetic JS events.
    Stateless implementation to avoid Tkinter greenlet thread crashes.
    """
    
    def __init__(self):
        self._connected = False
        self.ws_url = None
        self._cached_working_target_ws: Optional[str] = None
        self._session_active = False
        self._session_pw = None
        self._session_browser = None
        self._session_context = None
        self._session_page = None

    @staticmethod
    def _is_page_visible(page) -> bool:
        try:
            return bool(page.evaluate("document.visibilityState === 'visible'"))
        except Exception:
            return False

    @classmethod
    def _pick_visible_page(cls, pages):
        """
        Picks the tab the user is actually operating on.
        Prioritizes ballot, ticket, checkout, and event pages over background account/oauth tabs.
        """
        valid = []
        for p in pages:
            try:
                if not p.is_closed() and not p.url.startswith("chrome-extension://") and not p.url.startswith("devtools://"):
                    valid.append(p)
            except Exception:
                pass
        if not valid:
            return None
        non_blank = [p for p in valid if p.url not in ("about:blank", "")]
        candidates = non_blank or valid

        def _score_page(p):
            score = 0
            u = (p.url or "").lower()
            if any(k in u for k in ("ballot", "fixture", "checkout", "ticket", "event")):
                score += 50
            if any(k in u for k in ("account", "login", "oauth", "signin", "sign-in")):
                score -= 30
            if cls._is_page_visible(p):
                score += 10
            return score

        candidates.sort(key=_score_page, reverse=True)
        return candidates[0]

    def begin_session(self) -> bool:
        """
        Starts a persistent Playwright CDP session to reuse connection across actions,
        reducing per-field overhead from ~800ms to ~10ms.
        """
        if not self.ws_url:
            return False
        self._cached_working_target_ws = None
        if self._session_active and self._session_browser and self._session_page:
            return True
        try:
            self._session_pw = sync_playwright().start()
            self._session_browser = self._connect_cdp(self._session_pw)
            self._session_context = (
                self._session_browser.contexts[0]
                if self._session_browser.contexts
                else self._session_browser.new_context()
            )
            self._session_page = self._pick_visible_page(self._session_context.pages) or self._session_context.new_page()
            try:
                self._session_page.on("dialog", lambda dialog: dialog.accept())
            except Exception:
                pass
            self._session_active = True
            return True
        except Exception as e:
            print(f"[CDP Bridge] begin_session warning: {e}")
            self.end_session()
            return False

    def end_session(self):
        """Cleanly tears down active persistent Playwright session."""
        self._session_active = False
        self._cached_working_target_ws = None
        if self._session_browser:
            try:
                self._session_browser.close()
            except Exception:
                pass
            self._session_browser = None
        if self._session_pw:
            try:
                self._session_pw.stop()
            except Exception:
                pass
    def clear_target_cache(self):
        """Clears cached working target and refreshes visible page for clean row/tab transitions."""
        self._cached_working_target_ws = None
        if self._session_context:
            try:
                self._session_page = self._pick_visible_page(self._session_context.pages)
            except Exception:
                self._session_page = None

    def get_session_page(self) -> Optional[Page]:
        """Returns the active session page if valid and open."""
        if not self._session_active:
            return None
        try:
            # Keep the cached tab only while it is still the one on screen
            if (self._session_page and not self._session_page.is_closed()
                    and self._session_page.url not in ("about:blank", "")
                    and self._is_page_visible(self._session_page)):
                return self._session_page
            if self._session_context:
                picked = self._pick_visible_page(self._session_context.pages)
                if picked:
                    self._session_page = picked
                    return self._session_page
        except Exception:
            pass
        return None

    @contextlib.contextmanager
    def session(self):
        """Context manager for running a block of actions within a cached session."""
        was_active = self._session_active
        if not was_active:
            self.begin_session()
        try:
            yield self
        finally:
            if not was_active:
                self.end_session()

    def connect(self, ws_url: str):
        self.ws_url = ws_url
        self._connected = True
        self._cached_working_target_ws = None
        print(f"[CDP Bridge] Configured for WS URL: {ws_url}")

    def disconnect(self):
        self.end_session()
        self.ws_url = None
        self._cached_working_target_ws = None
        self._connected = False
        
    def is_alive(self) -> bool:
        if not self.ws_url:
            return False
        import urllib.parse
        try:
            parsed = urllib.parse.urlparse(self.ws_url)
            host = parsed.hostname or "127.0.0.1"
            port = parsed.port or 9222
            with socket.create_connection((host, port), timeout=2.0):
                self._connected = True
                return True
        except Exception:
            return False

    def _connect_cdp(self, p):
        if not self.ws_url:
            raise ConnectionError("CDP Bridge not connected.")
        try:
            return p.chromium.connect_over_cdp(self.ws_url, timeout=5000)
        except Exception as e:
            raise ConnectionError(f"CDP connection refused at {self.ws_url}: {e}")

    def evaluate_js(self, js_code: str):
        if not self.ws_url:
            return None
        if self._session_active:
            page = self.get_session_page()
            if page:
                try:
                    return page.evaluate(js_code)
                except Exception:
                    pass

        def _standalone():
            with sync_playwright() as p:
                browser = self._connect_cdp(p)
                try:
                    context = browser.contexts[0] if browser.contexts else browser.new_context()
                    page = self._pick_visible_page(context.pages) or context.new_page()
                    return page.evaluate(js_code)
                finally:
                    browser.close()

        return _safe_sync_playwright(_standalone)

    def evaluate_js_all_frames(self, js_code: str):
        """Runs JS across Playwright frames AND raw CDP targets (for OOPIF cross-origin iframes)."""
        aggregated_elements = []
        found_boolean = False
        title = ""
        url = ""
        
        # 1. Playwright pass
        def _pw_eval():
            nonlocal title, url, found_boolean
            if self._session_active:
                page = self.get_session_page()
                if not page:
                    return
                url = page.url
                try:
                    title = page.title()
                except Exception:
                    pass
                frames_to_check = []
                for f in page.frames:
                    try:
                        if not f.is_detached():
                            frames_to_check.append(f)
                    except Exception:
                        pass
                if not frames_to_check:
                    frames_to_check = [page]
                for frame in frames_to_check:
                    try:
                        res = frame.evaluate(js_code)
                        if res is True:
                            found_boolean = True
                        elif isinstance(res, list):
                            aggregated_elements.extend(res)
                        elif isinstance(res, dict):
                            if "elements" in res:
                                aggregated_elements.extend(res.get("elements", []))
                            else:
                                aggregated_elements.append(res)
                    except Exception:
                        pass
            else:
                with sync_playwright() as p:
                    browser = self._connect_cdp(p)
                    try:
                        context = browser.contexts[0] if browser.contexts else browser.new_context()
                        page = self._pick_visible_page(context.pages) or context.new_page()
                        url = page.url
                        try:
                            title = page.title()
                        except Exception:
                            pass
                        frames_to_check = []
                        for f in page.frames:
                            try:
                                if not f.is_detached():
                                    frames_to_check.append(f)
                            except Exception:
                                pass
                        if not frames_to_check:
                            frames_to_check = [page]
                        for frame in frames_to_check:
                            try:
                                res = frame.evaluate(js_code)
                                if res is True:
                                    found_boolean = True
                                elif isinstance(res, list):
                                    aggregated_elements.extend(res)
                                elif isinstance(res, dict):
                                    if "elements" in res:
                                        aggregated_elements.extend(res.get("elements", []))
                                    else:
                                        aggregated_elements.append(res)
                            except Exception:
                                pass
                    finally:
                        browser.close()

        try:
            if self._session_active:
                _pw_eval()
            else:
                _safe_sync_playwright(_pw_eval)
        except Exception as e:
            print(f"[CDP Bridge] Playwright pass error: {e}")

        # 2. Raw CDP targets pass (for cross-origin OOPIFs missed by Playwright)
        try:
            raw_res = _raw_ws_eval_all_targets(self.ws_url, js_code)
            if raw_res is True:
                found_boolean = True
            elif isinstance(raw_res, list):
                existing_selectors = {el.get("selector") for el in aggregated_elements if isinstance(el, dict) and el.get("selector")}
                for item in raw_res:
                    if isinstance(item, dict):
                        sel = item.get("selector")
                        if not sel or sel not in existing_selectors:
                            aggregated_elements.append(item)
                            if sel: existing_selectors.add(sel)
        except Exception as e:
            print(f"[CDP Bridge] Raw CDP pass error: {e}")

        if found_boolean:
            return True
        return {"title": title, "url": url, "elements": aggregated_elements}

    def bring_to_front(self):
        """Brings the active browser window/page to the foreground."""
        if not self.ws_url:
            return
        try:
            _raw_ws_eval(self.ws_url, "window.focus()")
        except Exception:
            pass

    def get_element_rect(self, selector: str) -> Optional[Dict[str, float]]:
        """Returns physical bounding client rect of element via raw CDP."""
        if not self.ws_url:
            return None
        safe_selector = json.dumps(selector)
        js = f"""
        (() => {{
            let el = document.querySelector({safe_selector});
            if (!el && {safe_selector}.includes('#')) {{
                let cleanId = {safe_selector}.replace(/.*#/, '').replace(/\\\\\\\\/g, '');
                el = document.getElementById(cleanId);
            }}
            if (!el) return null;
            let r = el.getBoundingClientRect();
            return {{ x: r.left, y: r.top, width: r.width, height: r.height }};
        }})()
        """
        try:
            if self._cached_working_target_ws:
                res = _raw_ws_eval(self._cached_working_target_ws, js, timeout_sec=0.2)
                if isinstance(res, dict) and "x" in res:
                    return res
            res = _raw_ws_eval(self.ws_url, js, timeout_sec=0.35)
            if isinstance(res, dict) and "x" in res:
                return res
            all_res = _raw_ws_eval_all_targets(self.ws_url, js, timeout_sec=0.25)
            for item in all_res if isinstance(all_res, list) else []:
                if isinstance(item, dict) and "x" in item:
                    return item
        except Exception:
            pass
        return None

    def get_window_position(self) -> Tuple[int, int]:
        """Returns (screenX, screenY) of active browser window."""
        if not self.ws_url:
            return (0, 0)
        try:
            res = _raw_ws_eval(self.ws_url, "({{ x: window.screenX, y: window.screenY }})")
            if isinstance(res, dict) and "x" in res:
                return (int(res["x"]), int(res["y"]))
        except Exception:
            pass
        return (0, 0)

    def _wait_for_form_ready(self, timeout_sec: float = 7.0) -> bool:
        """
        Polls until the form's first input is mounted and ready across CDP targets.
        Caches the active working target WebSocket upon discovery.
        """
        if not self.ws_url:
            return False
        start_t = time.time()
        probe_js = """(() => {
            let el = document.querySelector('#textbox-6, #textbox-12, #textbox-2, #date-15, #date-28, #dropdown-16, #dropdown-30, [id="19_10"], input.ee_answertext, [id^="textbox-"], [id^="date-"], [id^="dropdown-"], form.ee-form, [id*="1AFS"], [id*="1AEV"]');
            return el !== null;
        })()"""
        while time.time() - start_t < timeout_sec:
            success, working_ws = _raw_ws_eval_all_targets(self.ws_url, probe_js, stop_on_success=True, timeout_sec=0.25)
            if success and working_ws:
                self._cached_working_target_ws = working_ws
                print(f"[CDP Bridge] Form readiness verified on target: {working_ws}")
                return True
            time.sleep(0.12)
        return False

    def _navigate_page(self, page, url: str):
        """Helper to navigate a Playwright Page with reload detection and anchor scrolling."""
        try:
            page.on("dialog", lambda dialog: dialog.accept())
        except Exception:
            pass

        current_base = page.url.split('#')[0].rstrip('/')
        target_base = url.split('#')[0].rstrip('/')
        if current_base == target_base and page.url != "about:blank":
            print(f"[CDP Bridge] Same-page navigation detected ({target_base}). Resetting embedded form...")
            iframe_reset_js = """() => {
                let iframe = document.querySelector('iframe._lpSurveyEmbed, iframe[src*="edgbaston-comms"], iframe[id*="1AFS"], iframe[src*="ballot"]');
                if (iframe && iframe.src) {
                    iframe.src = iframe.src;
                    return true;
                }
                return false;
            }"""
            reset_done = False
            try:
                reset_done = page.evaluate(iframe_reset_js)
            except Exception:
                reset_done = False

            if not reset_done:
                print(f"[CDP Bridge] Embedded iframe not found or reload failed. Reloading full page...")
                try:
                    page.reload(wait_until="domcontentloaded", timeout=15000)
                except Exception as reload_err:
                    print(f"[CDP Bridge] Page reload warning: {reload_err}")
        else:
            page.goto(url, wait_until="domcontentloaded", timeout=25000)

        # Ensure target section, forms, or lazy cross-origin iframes are scrolled into view
        scroll_js = """([hash]) => {
            let el = null;
            if (hash) {
                el = document.getElementById(hash) || document.querySelector('#' + hash);
            }
            if (!el) {
                el = document.querySelector('iframe._lpSurveyEmbed, iframe[src*="edgbaston-comms"], iframe[id*="1AFS"], iframe, form, [role="form"]');
            }
            if (el) {
                el.scrollIntoView({ behavior: 'instant', block: 'center' });
                return true;
            }
            return false;
        }"""
        hash_target = url.split('#', 1)[1] if '#' in url else ""
        start_scroll = time.time()
        while time.time() - start_scroll < 5.0:
            try:
                if page.evaluate(scroll_js, [hash_target]):
                    break
            except Exception:
                pass
            time.sleep(0.15)
        # Allow brief hydration window for IntersectionObserver to mount lazy iframes
        time.sleep(0.2)

        # Readiness Probe: Ensure form elements are mounted and ready across CDP targets
        self._wait_for_form_ready(timeout_sec=7.0)

    def navigate(self, url: str):
        if not self.ws_url or not url:
            return
        self._cached_working_target_ws = None
        if self._session_active:
            page = self.get_session_page()
            if page:
                try:
                    self._navigate_page(page, url)
                    return
                except Exception as e:
                    print(f"[CDP Bridge] Session navigation error: {e}")

        def _standalone():
            with sync_playwright() as p:
                browser = self._connect_cdp(p)
                try:
                    context = browser.contexts[0] if browser.contexts else browser.new_context()
                    page = self._pick_visible_page(context.pages) or context.new_page()
                    try:
                        self._navigate_page(page, url)
                    except Exception as e:
                        print(f"[CDP Bridge] Navigation timeout/error (ignoring): {e}")
                finally:
                    browser.close()

        _safe_sync_playwright(_standalone)

    def get_active_url(self) -> str:
        """Returns the current page URL of the connected browser target."""
        if not self.ws_url:
            return ""
        try:
            url = self.evaluate_js("window.location.href")
            return str(url) if url else ""
        except Exception:
            return ""

    def wait_for_idle(self, timeout_ms: int = 5000):
        if not self.ws_url:
            return
        if self._session_active:
            page = self.get_session_page()
            if page:
                try:
                    page.wait_for_load_state("networkidle", timeout=timeout_ms)
                except Exception:
                    pass
                return

        def _standalone():
            try:
                with sync_playwright() as p:
                    browser = self._connect_cdp(p)
                    try:
                        context = browser.contexts[0] if browser.contexts else browser.new_context()
                        page = self._pick_visible_page(context.pages) or context.new_page()
                        try:
                            page.wait_for_load_state("networkidle", timeout=timeout_ms)
                        except Exception:
                            pass
                    finally:
                        browser.close()
            except Exception:
                pass

        try:
            _safe_sync_playwright(_standalone)
        except Exception:
            pass

    def take_screenshot(self, quality: int = 60, format: str = "jpeg") -> Optional[bytes]:
        """Captures a viewport screenshot using fast raw CDP target WebSocket with Playwright fallback."""
        if not self.ws_url:
            return None

        # 1. Fast Raw CDP target WebSocket screenshot (works 100% on NST Browser, Antidetect, and Chromium without Playwright errors)
        try:
            target_ws = self._cached_working_target_ws
            if not target_ws and self.ws_url:
                port = self.ws_url.split(":")[2].split("/")[0]
                res = requests.get(f"http://127.0.0.1:{port}/json/list", timeout=0.6)
                if res.ok:
                    targets = res.json()
                    for t in targets:
                        if t.get("type") == "page" and t.get("webSocketDebuggerUrl"):
                            target_ws = t.get("webSocketDebuggerUrl")
                            break
                    if not target_ws and targets:
                        target_ws = targets[0].get("webSocketDebuggerUrl")
            if target_ws:
                cdp_res = _raw_ws_call(target_ws, "Page.captureScreenshot", {"format": format, "quality": quality}, timeout_sec=0.8)
                if cdp_res and "data" in cdp_res:
                    return base64.b64decode(cdp_res["data"])
        except Exception:
            pass

        # 2. Playwright session / standalone fallback
        if self._session_active:
            page = self.get_session_page()
            if page:
                try:
                    return page.screenshot(type=format, quality=quality)
                except Exception:
                    pass

        def _standalone():
            try:
                with sync_playwright() as p:
                    browser = self._connect_cdp(p)
                    try:
                        context = browser.contexts[0] if browser.contexts else browser.new_context()
                        page = self._pick_visible_page(context.pages) or context.new_page()
                        return page.screenshot(type=format, quality=quality)
                    finally:
                        browser.close()
            except Exception:
                return None

        try:
            return _safe_sync_playwright(_standalone)
        except Exception:
            return None

    def _execute_on_page(self, page, selector: str, text: Optional[str], is_optional: bool, max_wait: float, fast_fill: bool = False) -> bool:
        """Executes locator search and DOM interaction on an active Playwright page."""
        # Smart Direct DOM Injection (Executed first for 100% reliable dropdowns, dates, checkboxes, inputs)
        js_injection = f"""([sel, val]) => {{
{_build_dom_action_js('sel', 'val')}
        }}"""
        try:
            if page.evaluate(js_injection, [selector, text]):
                if not fast_fill:
                    time.sleep(0.04)
                return True
            for frame in page.frames:
                try:
                    if frame.evaluate(js_injection, [selector, text]):
                        if not fast_fill:
                            time.sleep(0.04)
                        return True
                except Exception:
                    pass
        except Exception:
            pass

        safe_selector = json.dumps(selector)
        target_frame = page
        locator = None
        is_present = False

        start_time = time.time()
        effective_max_wait = 0.05 if (fast_fill and self._cached_working_target_ws) else max_wait
        import re
        safe_pw_selector = re.sub(r'#(\d[\w\-]*)', r'[id="\1"]', selector)
        compound_match = re.search(r'(\d+)[_\-](\d+)', selector)
        num_match = re.search(r'(\d+)', selector)
        fallback_selector = None
        if compound_match:
            fallback_selector = f'input[name="{compound_match.group(1)}"][value="{compound_match.group(2)}"], input[name="{compound_match.group(1)}[]"][value="{compound_match.group(2)}"], input[value="{compound_match.group(2)}"]'
        elif num_match:
            fallback_selector = f'input[name="{num_match.group(1)}"], select[name="{num_match.group(1)}"]'

        while time.time() - start_time <= effective_max_wait:
            for s_try in [safe_pw_selector, selector]:
                try:
                    floc = page.locator(s_try).first
                    if floc.count() > 0:
                        locator = floc
                        target_frame = page
                        is_present = True
                        break
                except Exception:
                    pass
            if not is_present and fallback_selector:
                try:
                    floc_fb = page.locator(fallback_selector).first
                    if floc_fb.count() > 0:
                        locator = floc_fb
                        target_frame = page
                        is_present = True
                except Exception:
                    pass
            if is_present:
                break

            for frame in page.frames:
                for s_try in [safe_pw_selector, selector]:
                    try:
                        floc = frame.locator(s_try).first
                        if floc.count() > 0:
                            locator = floc
                            target_frame = frame
                            is_present = True
                            break
                    except Exception:
                        pass
                if not is_present and fallback_selector:
                    try:
                        floc_fb = frame.locator(fallback_selector).first
                        if floc_fb.count() > 0:
                            locator = floc_fb
                            target_frame = frame
                            is_present = True
                    except Exception:
                        pass
                if is_present:
                    break

            if is_present:
                break
            time.sleep(0.02 if fast_fill else 0.15)

        if not is_present or locator is None:
            return False

        try:
            page.bring_to_front()
        except Exception:
            pass
        try:
            locator.scroll_into_view_if_needed(timeout=600 if fast_fill else 1500)
        except Exception:
            pass

        info = target_frame.evaluate("""(sel) => {
            let el = null;
            let parts = String(sel || '').split(',').map(s => s.trim()).filter(Boolean);
            for (let s of parts) {
                if (el) break;
                try { el = document.querySelector(s); } catch(e) {}
                if (!el && s.includes('#')) {
                    let cleanId = s.replace(/^.*#/, '').replace(/\\\\/g, '').split(/[\\s:\\[\\.]/)[0].trim();
                    if (cleanId) {
                        el = document.getElementById(cleanId) || document.querySelector(`[id="${cleanId}"]`);
                    }
                }
            }
            if (el && !['select', 'input', 'textarea'].includes((el.tagName || '').toLowerCase())) {
                el = el.querySelector('select, input[type="checkbox"], input[type="radio"], input, textarea') || el;
            }
            return el ? { tag: (el.tagName || '').toLowerCase(), type: (el.type || '').toLowerCase() } : null;
        }""", selector) or {}
        el_tag = info.get('tag', '')
        el_type = info.get('type', '')

        if el_tag == "select":
            if locator.locator("select").count() > 0:
                locator = locator.locator("select").first
            if text is not None and text != "":
                str_text = str(text).strip()
                is_country = "country" in selector.lower() or str_text.lower() in ("uk", "gb", "united kingdom", "great britain", "england")
                opt_selected = False
                if is_country:
                    try:
                        locator.select_option(value="GB", timeout=1000 if fast_fill else 2000)
                        opt_selected = True
                    except Exception:
                        pass
                    if not opt_selected:
                        try:
                            locator.select_option(label="United Kingdom", timeout=1000 if fast_fill else 2000)
                            opt_selected = True
                        except Exception:
                            pass

                if not opt_selected:
                    try:
                        locator.select_option(label=str_text, timeout=1000 if fast_fill else 2000)
                        opt_selected = True
                    except Exception:
                        pass

                if not opt_selected:
                    try:
                        locator.select_option(value=str_text, timeout=1000 if fast_fill else 2000)
                        opt_selected = True
                    except Exception:
                        pass

                if not opt_selected:
                    try:
                        opt_selected = target_frame.evaluate("""([sel, val]) => {
                            let el = document.querySelector(sel);
                            if (!el && sel.includes('#')) {
                                let cleanId = sel.replace(/.*#/, '').replace(/\\\\/g, '');
                                el = document.getElementById(cleanId);
                            }
                            if (el && el.tagName.toLowerCase() !== 'select' && el.querySelector('select')) {
                                el = el.querySelector('select');
                            }
                            if (!el) return false;
                            let opts = Array.from(el.options);
                            let sVal = String(val).trim().toLowerCase();
                            let opt = opts.find(o => (o.text || '').trim().toLowerCase() === sVal || (o.value || '').trim().toLowerCase() === sVal);
                            if (!opt) {
                                if (sVal === 'male') {
                                    opt = opts.find(o => /\bmale\b/i.test(o.text || '') && !/\bfemale\b/i.test(o.text || ''));
                                } else if (sVal === 'female') {
                                    opt = opts.find(o => /\bfemale\b/i.test(o.text || ''));
                                } else if (sVal === 'no') {
                                    opt = opts.find(o => /^no\b/i.test((o.text || '').trim()));
                                } else if (sVal === 'uk' || sVal === 'united kingdom' || sVal === 'gb' || sVal === 'great britain' || sVal === 'england' || String(sel).toLowerCase().includes('country')) {
                                    opt = opts.find(o => {
                                        let t = (o.text || '').trim().toLowerCase();
                                        let v = (o.value || '').trim().toLowerCase();
                                        if (t.includes('ukrain') || v === 'ua' || v === 'ukr') return false;
                                        return /united\\s*kingdom|great\\s*britain/i.test(t) || v === 'gb' || v === 'uk' || v === 'gbr';
                                    });
                                }
                            }
                            if (!opt) {
                                if (sVal === 'uk' || sVal === 'united kingdom' || sVal === 'gb' || sVal === 'great britain' || sVal === 'england' || String(sel).toLowerCase().includes('country')) {
                                    opt = opts.find(o => {
                                        let t = (o.text || '').trim().toLowerCase();
                                        let v = (o.value || '').trim().toLowerCase();
                                        if (t.includes('ukrain') || v === 'ua' || v === 'ukr') return false;
                                        return /united\\s*kingdom|great\\s*britain/i.test(t) || v === 'gb' || v === 'uk' || v === 'gbr';
                                    });
                                }
                            }
                            if (!opt) {
                                opt = opts.find(o => {
                                    let t = (o.text || '').trim().toLowerCase();
                                    if (['uk', 'gb', 'united kingdom', 'great britain'].includes(sVal) && (t.includes('ukrain') || t.startsWith('ukrain'))) return false;
                                    return t.includes(sVal) || sVal.includes(t);
                                });
                            }
                            if (opt) {
                                el.value = opt.value;
                                opt.selected = true;
                                el.dispatchEvent(new Event('input', { bubbles: true }));
                                el.dispatchEvent(new Event('change', { bubbles: true }));
                                return true;
                            }
                            return false;
                        }""", [selector, str_text])
                    except Exception:
                        pass

                if not opt_selected:
                    if is_country:
                        try:
                            locator.select_option(value="GB", timeout=800 if fast_fill else 1500)
                        except Exception:
                            pass
                    else:
                        try:
                            locator.select_option(index=1, timeout=800 if fast_fill else 1500)
                        except Exception:
                            pass
            else:
                locator.click(timeout=1000 if fast_fill else 2000, force=True)
        elif el_type == "checkbox":
            if locator.locator('input[type="checkbox"]').count() > 0:
                locator = locator.locator('input[type="checkbox"]').first
            try:
                if not locator.is_checked():
                    locator.check(force=True, timeout=1000 if fast_fill else 2000)
            except Exception:
                locator.click(timeout=1000 if fast_fill else 2000, force=True)
        elif el_type == "radio":
            if locator.locator('input[type="radio"]').count() > 0:
                locator = locator.locator('input[type="radio"]').first
            try:
                locator.check(force=True, timeout=1000 if fast_fill else 2000)
            except Exception:
                locator.click(timeout=1000 if fast_fill else 2000, force=True)
                try:
                    locator.select_option(label=str_text, timeout=1000 if fast_fill else 2000)
                    opt_selected = True
                except Exception:
                    pass

                if not opt_selected:
                    try:
                        locator.select_option(value=str_text, timeout=1000 if fast_fill else 2000)
                        opt_selected = True
                    except Exception:
                        pass

                if not opt_selected:
                    try:
                        opt_selected = target_frame.evaluate("""([sel, val]) => {
                            let el = document.querySelector(sel);
                            if (!el && sel.includes('#')) {
                                let cleanId = sel.replace(/.*#/, '').replace(/\\\\/g, '');
                                el = document.getElementById(cleanId);
                            }
                            if (!el) return false;
                            let opts = Array.from(el.options);
                            let sVal = String(val).trim().toLowerCase();
                            let opt = opts.find(o => (o.text || '').trim().toLowerCase() === sVal || (o.value || '').trim().toLowerCase() === sVal);
                            if (!opt) {
                                if (sVal === 'uk' || sVal === 'united kingdom' || sVal === 'gb' || sVal === 'great britain' || sVal === 'england' || String(sel).toLowerCase().includes('country')) {
                                    opt = opts.find(o => {
                                        let t = (o.text || '').trim().toLowerCase();
                                        let v = (o.value || '').trim().toLowerCase();
                                        if (t.includes('ukrain') || v === 'ua' || v === 'ukr') return false;
                                        return /united\\s*kingdom|great\\s*britain/i.test(t) || v === 'gb' || v === 'uk' || v === 'gbr';
                                    });
                                }
                            }
                            if (!opt) {
                                opt = opts.find(o => {
                                    let t = (o.text || '').trim().toLowerCase();
                                    if (['uk', 'gb', 'united kingdom', 'great britain'].includes(sVal) && (t.includes('ukrain') || t.startsWith('ukrain'))) return false;
                                    return t.includes(sVal) || sVal.includes(t);
                                });
                            }
                            if (opt) {
                                el.value = opt.value;
                                opt.selected = true;
                                el.dispatchEvent(new Event('input', { bubbles: true }));
                                el.dispatchEvent(new Event('change', { bubbles: true }));
                                return true;
                            }
                            return false;
                        }""", [selector, str_text])
                    except Exception:
                        pass

                if not opt_selected:
                    if is_country:
                        try:
                            locator.select_option(value="GB", timeout=800 if fast_fill else 1500)
                        except Exception:
                            pass
                    else:
                        try:
                            locator.select_option(index=1, timeout=800 if fast_fill else 1500)
                        except Exception:
                            pass
            else:
                locator.click(timeout=1000 if fast_fill else 2000, force=True)
        elif el_type == "checkbox":
            try:
                if not locator.is_checked():
                    locator.check(force=True, timeout=1000 if fast_fill else 2000)
            except Exception:
                locator.click(timeout=1000 if fast_fill else 2000, force=True)
        elif el_type == "radio":
            try:
                locator.check(force=True, timeout=1000 if fast_fill else 2000)
            except Exception:
                locator.click(timeout=1000 if fast_fill else 2000, force=True)
        else:
            if text is not None and text != "":
                locator.fill(str(text), timeout=1500 if fast_fill else 3000, force=True)
                if not fast_fill:
                    time.sleep(0.04)
                    try:
                        current_val = locator.input_value(timeout=500)
                        if current_val != str(text):
                            locator.fill(str(text), timeout=1000, force=True)
                            target_frame.evaluate("""([sel, val]) => {
                                let el = document.querySelector(sel);
                                if (!el && sel.includes('#')) {
                                    let cleanId = sel.replace(/.*#/, '').replace(/\\\\/g, '');
                                    el = document.getElementById(cleanId);
                                }
                                if (el) {
                                    let setter = Object.getOwnPropertyDescriptor(window.HTMLInputElement.prototype, 'value')?.set;
                                    if (setter) setter.call(el, val);
                                    else el.value = val;
                                    el.dispatchEvent(new Event('input', { bubbles: true }));
                                    el.dispatchEvent(new Event('change', { bubbles: true }));
                                }
                            }""", [selector, str(text)])
                    except Exception:
                        pass
            else:
                locator.click(timeout=1000 if fast_fill else 2000, force=True)
        return True

    def perform_action(self, selector: str, text: Optional[str] = None, error_policy: str = "stop", timeout_ms: int = 2500, fast_fill: bool = False) -> bool:
        if not self.ws_url:
            raise ConnectionError("CDP Bridge not connected.")

        safe_selector = json.dumps(selector)
        is_cookie_modal = any(
            term in selector.lower() for term in ["onetrust", "cookie", "consent", "gdpr", "modal-close"]
        )
        is_skip = (error_policy == "skip")

        # Cookie banners get a fast 0.2s check. Form fields and buttons get at least 2.5s (or specified timeout_ms).
        timeout_sec = 0.2 if is_cookie_modal else max(2.5, timeout_ms / 1000.0)
        max_wait = 0.05 if fast_fill else min(2.5, timeout_sec)

        # Direct DOM JS injection for raw CDP target execution
        raw_js = f"""
        (() => {{
{_build_dom_action_js(selector, text)}
        }})()
        """

        deadline = time.time() + timeout_sec
        while True:
            # 0. Instant cached raw CDP target (sub-millisecond direct injection)
            if self._cached_working_target_ws:
                try:
                    cached_res = _raw_ws_eval(self._cached_working_target_ws, raw_js, timeout_sec=0.2)
                    if cached_res is True:
                        return True
                except Exception:
                    pass
                self._cached_working_target_ws = None

            # 1. Instant Raw CDP Direct WebSocket Evaluation (scans prioritized OOPIF iframes & pages directly)
            raw_res, working_ws = _raw_ws_eval_all_targets(self.ws_url, raw_js, stop_on_success=True, timeout_sec=0.25)
            if raw_res is True:
                if working_ws:
                    self._cached_working_target_ws = working_ws
                return True

            # 2. Playwright fallback if raw WebSocket direct evaluation misses
            if self._session_active and self._session_page:
                try:
                    if self._execute_on_page(self._session_page, selector, text, is_skip or is_cookie_modal, max_wait, fast_fill):
                        return True
                except Exception:
                    pass
            elif not self._session_active:
                pw_success = False
                def _standalone_action():
                    nonlocal pw_success
                    try:
                        with sync_playwright() as p:
                            browser = self._connect_cdp(p)
                            try:
                                context = browser.contexts[0] if browser.contexts else browser.new_context()
                                page = self._pick_visible_page(context.pages)
                                if page:
                                    pw_success = self._execute_on_page(page, selector, text, is_skip or is_cookie_modal, max_wait, fast_fill)
                            finally:
                                browser.close()
                    except Exception:
                        pass

                try:
                    _safe_sync_playwright(_standalone_action)
                except Exception:
                    pass

                if pw_success:
                    return True

            if time.time() >= deadline:
                if is_skip or is_cookie_modal:
                    return True
                break
            time.sleep(0.04 if fast_fill else 0.1)

        raise Exception(f"CDP Element '{selector}' not found on page or cross-origin iframes.")

    def handle_email_verification_gate(self, target_email: str = "", timeout_sec: float = 90.0) -> bool:
        """
        Intelligent Azure AD B2C Email Verification Gate.
        If an email verification code is requested on screen (#email_ver_input):
        1. Fast-fetches code from any open email client / AYCD Inbox on localhost.
        2. Auto-fills code and clicks #email_ver_but_verify.
        3. Monitors until verification succeeds or user enters manually.
        Returns True when verification is complete and the rest of the form is accessible.
        """
        if not self.ws_url:
            return False

        check_js = """
        (() => {
            let verInput = document.querySelector('#email_ver_input, input[id*="email_ver_input" i]');
            let verBtn = document.querySelector('#email_ver_but_verify, button[id*="email_ver_but_verify" i]');
            let isVerifying = verInput && verInput.offsetParent !== null && verBtn && verBtn.offsetParent !== null;
            let isVerified = document.querySelector('#newPassword, input[id="newPassword" i]') !== null ||
                             document.querySelector('#email_ver_but_edit') !== null;
            return { isVerifying: !!isVerifying, isVerified: !!isVerified };
        })()
        """

        try:
            status, _ = _raw_ws_eval_all_targets(self.ws_url, check_js, stop_on_success=True, timeout_sec=0.3)
            if isinstance(status, dict) and status.get("isVerified"):
                return True
            if not isinstance(status, dict) or not status.get("isVerifying"):
                return True

            deadline = time.time() + timeout_sec
            otp_attempted = False
            while time.time() < deadline:
                status, _ = _raw_ws_eval_all_targets(self.ws_url, check_js, stop_on_success=True, timeout_sec=0.25)
                if isinstance(status, dict) and status.get("isVerified"):
                    return True

                if not otp_attempted or int(time.time()) % 3 == 0:
                    otp = find_email_otp(target_email)
                    if otp:
                        fill_otp_js = f"""
                        (() => {{
                            let verInput = document.querySelector('#email_ver_input, input[id*="email_ver_input" i]');
                            let verBtn = document.querySelector('#email_ver_but_verify, button[id*="email_ver_but_verify" i]');
                            if (verInput && verBtn) {{
                                let setter = Object.getOwnPropertyDescriptor(window.HTMLInputElement.prototype, 'value')?.set;
                                if (setter) setter.call(verInput, '{otp}');
                                else verInput.value = '{otp}';
                                verInput.dispatchEvent(new Event('input', {{ bubbles: true }}));
                                verInput.dispatchEvent(new Event('change', {{ bubbles: true }}));
                                verBtn.click();
                                return true;
                            }}
                            return false;
                        }})()
                        """
                        _raw_ws_eval_all_targets(self.ws_url, fill_otp_js, stop_on_success=True, timeout_sec=0.4)
                        otp_attempted = True
                        time.sleep(1.0)
                        continue

                time.sleep(0.5)

            return False
        except Exception:
            return True

    def audit_and_repair_form(self, fields: list) -> list[str]:
        """
        Form Integrity Guard: Checks if required text input fields on the active page/iframe are empty.
        If any field is empty, immediately re-injects the expected value.
        fields: list of dicts [{'selector': '...', 'text': '...', 'name': '...'}]
        Returns list of field names that were repaired.
        """
        if not self.ws_url or not fields:
            return []

        repair_js = f"""
        (() => {{
            let fields = {json.dumps(fields)};
            let repaired = [];

            let isRepeatEmailElem = (elem) => {{
                if (!elem) return false;
                let p = (elem.getAttribute('placeholder') || '').toLowerCase();
                let n = (elem.getAttribute('name') || '').toLowerCase();
                let id = (elem.getAttribute('id') || '').toLowerCase();
                let s = (elem.getAttribute('slug') || '').toLowerCase();
                let aria = (elem.getAttribute('aria-label') || '').toLowerCase();
                let l = (elem.closest('label, .field, .form-group, div')?.innerText || '').toLowerCase();
                return p.includes('repeat email') || p.includes('repeat_email') || p.includes('confirm email')
                    || n.includes('repeatemail') || n.includes('repeat_email') || n.includes('confirmemail')
                    || id.includes('repeatemail') || id.includes('repeat_email') || id.includes('confirmemail')
                    || s.includes('repeat_email') || s.includes('repeatemail')
                    || aria.includes('repeat email') || aria.includes('confirm email')
                    || /repeat\\s*email|confirm\\s*email/i.test(l);
            }};

            let isEmailElem = (elem) => {{
                if (!elem) return false;
                if (elem.type === 'email') return true;
                let p = (elem.getAttribute('placeholder') || '').toLowerCase();
                let n = (elem.getAttribute('name') || '').toLowerCase();
                let id = (elem.getAttribute('id') || '').toLowerCase();
                let s = (elem.getAttribute('slug') || '').toLowerCase();
                let aria = (elem.getAttribute('aria-label') || '').toLowerCase();
                return p.includes('email') || n.includes('email') || id.includes('email') || s.includes('email') || aria.includes('email');
            }};

            for (let f of fields) {{
                let sel = f.selector;
                let text = String(f.text || '').trim();
                let name = f.name || sel;
                if (!text || text === '') continue;

                let lowerSel = String(sel || '').toLowerCase();
                let lowerName = String(name || '').toLowerCase();
                let isEmailField = lowerSel.includes('email') || lowerName.includes('email') || lowerSel.includes('textbox-2');
                let isRepeatField = lowerSel.includes('repeat') || lowerName.includes('repeat') || lowerSel.includes('confirm') || lowerName.includes('confirm');

                let el = null;
                let parts = String(sel || '').split(',').map(s => s.trim()).filter(Boolean);
                for (let s of parts) {{
                    if (el) break;
                    try {{ el = document.querySelector(s); }} catch(e) {{}}
                    if (!el && s.includes('#')) {{
                        let cleanId = s.replace(/^.*#/, '').replace(/\\\\/g, '').split(/[\\s:\\[\\.]/)[0].trim();
                        if (cleanId) {{
                            el = document.getElementById(cleanId);
                            if (!el) {{
                                try {{ el = document.querySelector(`[id="${{cleanId}}"]`); }} catch(e) {{}}
                            }}
                        }}
                    }}
                }}
                if (!el) {{
                    for (let s of parts) {{
                        if (el) break;
                        let trimmedS = s.trim();
                        let mCompound = trimmedS.match(/^(?:#|input|\\[name=)?(\\d+)[_\\-](\\d+)\\]?$/);
                        if (mCompound) {{
                            try {{
                                el = document.querySelector(`input[name="${{mCompound[1]}}"][value="${{mCompound[2]}}"], input:not([type="hidden"])[value="${{mCompound[2]}}"][id*="${{mCompound[1]}}"]`);
                            }} catch(e) {{}}
                            if (el) break;
                        }}
                        let mExplicit = trimmedS.match(/^(?:#|(?:input|select|textarea)?\\[(?:name|id)=['"]?(\\d+)['"]?\\]|(?:dropdown|date|input|field|textbox)-(\\d+)|(\\d+))$/i);
                        if (mExplicit) {{
                            let num = mExplicit[1] || mExplicit[2] || mExplicit[3];
                            if (num) {{
                                try {{
                                    el = document.querySelector(`select[name="${{num}}"], input:not([type="hidden"])[name="${{num}}"], select[id$="${{num}}"], input:not([type="hidden"])[id$="${{num}}"]`);
                                }} catch(e) {{}}
                                if (el) break;
                            }}
                        }}
                    }}
                }}
                if (el && !['select', 'input', 'textarea'].includes((el.tagName || '').toLowerCase())) {{
                    el = el.querySelector('select, input:not([type="hidden"]), textarea') || null;
                }}

                if (el && isRepeatEmailElem(el) && !isRepeatField) el = null;
                if (el && isEmailElem(el) && !isEmailField) el = null;
                if (el && (lowerSel.includes('ticket') || lowerName.includes('ticket')) && isEmailElem(el)) el = null;

                if (el) {{
                    let tag = (el.tagName || '').toLowerCase();
                    let curVal = String(el.value || '').trim();
                    if (tag === 'select') {{
                        if (!curVal || curVal === '' || curVal === '0') {{
                            let opts = Array.from(el.options);
                            let lower = text.toLowerCase();
                            let opt = null;
                            if (lower === 'male') {{
                                opt = opts.find(o => /\\bmale\\b/i.test(o.text || '') && !/\\bfemale\\b/i.test(o.text || ''));
                            }} else if (lower === 'female') {{
                                opt = opts.find(o => /\\bfemale\\b/i.test(o.text || ''));
                            }} else if (lower === 'no') {{
                                opt = opts.find(o => /^no\\b/i.test((o.text || '').trim()) || (o.value || '').trim().toLowerCase() === 'no');
                            }} else if (lower === 'uk' || lower === 'united kingdom' || lower === 'gb' || lower === 'great britain' || lower === 'england' || String(sel).toLowerCase().includes('country')) {{
                                opt = opts.find(o => {{
                                    let t = (o.text || '').trim().toLowerCase();
                                    let v = (o.value || '').trim().toLowerCase();
                                    if (t.includes('ukrain') || v === 'ua' || v === 'ukr') return false;
                                    return /united\\s*kingdom|great\\s*britain/i.test(t) || v === 'gb' || v === 'uk' || v === 'gbr';
                                }});
                                if (!opt) {{
                                    opt = opts.find(o => (o.value || '').toUpperCase() === 'GB');
                                }}
                            }} else {{
                                opt = opts.find(o => (o.text || '').trim().toLowerCase() === lower || (o.value || '').trim().toLowerCase() === lower)
                                       || opts.find(o => {{
                                           let t = (o.text || '').trim().toLowerCase();
                                           if (lower === 'uk' && t.startsWith('ukrain')) return false;
                                           return t.startsWith(lower);
                                       }});

                            }}
                            if (opt) {{
                                let selectSetter = Object.getOwnPropertyDescriptor(window.HTMLSelectElement.prototype, 'value')?.set;
                                if (selectSetter) selectSetter.call(el, opt.value);
                                else el.value = opt.value;
                                opt.selected = true;
                                el.selectedIndex = opt.index;
                                el.dispatchEvent(new Event('input', {{ bubbles: true }}));
                                el.dispatchEvent(new Event('change', {{ bubbles: true }}));
                                repaired.push(name);
                            }}
                        }}
                    }} else if (el.type === 'checkbox') {{
                        if (!el.checked) {{
                            el.checked = true;
                            el.dispatchEvent(new Event('input', {{ bubbles: true }}));
                            el.dispatchEvent(new Event('change', {{ bubbles: true }}));
                            repaired.push(name);
                        }}
                    }} else if (el.type === 'radio') {{
                        let want = text.toLowerCase();
                        let group = el.name
                            ? Array.from(document.querySelectorAll('input[type="radio"]')).filter(r => r.name === el.name)
                            : [el];
                        const _getRL = (r) => {{
                            let lbl = '';
                            if (r.id) {{
                                try {{
                                    let l = document.querySelector('label[for="' + CSS.escape(r.id) + '"]');
                                    if (l) lbl = l.innerText || l.textContent || '';
                                }} catch(e) {{}}
                            }}
                            if (!lbl && r.closest('label')) lbl = r.closest('label').innerText || '';
                            if (!lbl && r.nextSibling && r.nextSibling.textContent) lbl = r.nextSibling.textContent;
                            if (!lbl && r.parentElement) lbl = r.parentElement.innerText || '';
                            return (lbl || '').trim().toLowerCase();
                        }};
                        let targetRadio = group.find(r => {{
                            let rv = (r.value || '').trim().toLowerCase();
                            let rl = _getRL(r);
                            return rv === want || rl === want || (want === 'male' && (rv === 'm' || rl === 'm')) || (want === 'female' && (rv === 'f' || rl === 'f'));
                        }}) || group.find(r => {{
                            let rv = (r.value || '').trim().toLowerCase();
                            let rl = _getRL(r);
                            let rid = (r.id || '').trim().toLowerCase();
                            return rv.includes(want) || rl.includes(want) || rid.includes(want);
                        }}) || el;
                        if (!targetRadio.checked) {{
                            targetRadio.checked = true;
                            targetRadio.dispatchEvent(new Event('input', {{ bubbles: true }}));
                            targetRadio.dispatchEvent(new Event('change', {{ bubbles: true }}));
                            repaired.push(name);
                        }}
                    }} else if (el.type === 'date' || (el.id && el.id.toLowerCase().includes('date')) || (el.name && el.name.toLowerCase().includes('date'))) {{
                        if (!curVal || curVal === '') {{
                            let sVal = String(text).trim();
                            let parts = sVal.split(/[\\/\\-\\.]/);
                            let isoDate = sVal;
                            if (parts.length === 3) {{
                                if (parts[0].length === 4) {{
                                    isoDate = `${{parts[0]}}-${{parts[1].padStart(2, '0')}}-${{parts[2].padStart(2, '0')}}`;
                                }} else if (parts[2].length === 4) {{
                                    let p0 = parseInt(parts[0], 10);
                                    let p1 = parseInt(parts[1], 10);
                                    let month = p0, day = p1;
                                    if (p0 > 12 && p1 <= 12) {{ day = p0; month = p1; }}
                                    isoDate = `${{parts[2]}}-${{String(month).padStart(2, '0')}}-${{String(day).padStart(2, '0')}}`;
                                }}
                            }}
                            let setter = Object.getOwnPropertyDescriptor(window.HTMLInputElement.prototype, 'value')?.set;
                            if (setter) setter.call(el, isoDate);
                            else el.value = isoDate;
                            try {{
                                let d = new Date(isoDate);
                                if (!isNaN(d.getTime())) el.valueAsDate = d;
                            }} catch(e) {{}}
                            el.dispatchEvent(new Event('input', {{ bubbles: true }}));
                            el.dispatchEvent(new Event('change', {{ bubbles: true }}));
                            el.dispatchEvent(new Event('blur', {{ bubbles: false }}));
                            repaired.push(name);
                        }}
                    }} else if (!curVal || curVal === '') {{
                        el.focus();
                        let sVal = text;
                        if ((el.type === 'tel' || (el.className || '').includes('iti__tel-input') || (el.placeholder || '').includes('7400') || sel.includes('textbox-2')) && /^[7]\\d{{9}}$/.test(sVal.replace(/\\D/g, ''))) {{
                            sVal = '0' + sVal.replace(/\\D/g, '');
                        }}
                        let setter = Object.getOwnPropertyDescriptor(window.HTMLInputElement.prototype, 'value')?.set
                                  || Object.getOwnPropertyDescriptor(window.HTMLTextAreaElement.prototype, 'value')?.set;
                        if (setter) setter.call(el, sVal);
                        else el.value = sVal;
                        if (el._valueTracker) el._valueTracker.setValue('');
                        try {{
                            el.dispatchEvent(new InputEvent('input', {{ bubbles: true, cancelable: true, inputType: 'insertText', data: sVal }}));
                        }} catch(e) {{}}
                        el.dispatchEvent(new Event('input', {{ bubbles: true }}));
                        el.dispatchEvent(new Event('change', {{ bubbles: true }}));
                        el.dispatchEvent(new Event('blur', {{ bubbles: false }}));
                        repaired.push(name);
                    }}
                }}
            }}
            return repaired;
        }})()
        """
        repaired_names = []
        if self._cached_working_target_ws:
            try:
                res = _raw_ws_eval(self._cached_working_target_ws, repair_js, timeout_sec=0.4)
                if isinstance(res, list):
                    repaired_names.extend([item for item in res if isinstance(item, str)])
            except Exception:
                pass

        if not repaired_names:
            try:
                all_res = _raw_ws_eval_all_targets(self.ws_url, repair_js, stop_on_success=False, timeout_sec=0.4)
                if isinstance(all_res, list):
                    for item in all_res:
                        if isinstance(item, str):
                            repaired_names.append(item)
                        elif isinstance(item, list):
                            repaired_names.extend([sub for sub in item if isinstance(sub, str)])
            except Exception:
                pass

        return list(set(repaired_names))

