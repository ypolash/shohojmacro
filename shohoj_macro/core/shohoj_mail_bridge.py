"""
Shohoj Mail Local HTTP Bridge Client
Connects Shohoj Macro to a running Shohoj Mail instance (http://127.0.0.1:5055)
for instant OTP retrieval, on-demand IMAP sync, and account listing.
"""

import os
from typing import Optional
import requests


DEFAULT_BRIDGE_URL = "http://127.0.0.1:5055"


def get_bridge_url() -> str:
    return os.environ.get("SHOHOJ_MAIL_API_URL", DEFAULT_BRIDGE_URL).rstrip("/")


def is_shohoj_mail_running(timeout: float = 0.35) -> bool:
    """Returns True if Shohoj Mail's local HTTP bridge is reachable."""
    try:
        resp = requests.get(f"{get_bridge_url()}/api/health", timeout=timeout)
        return resp.ok and bool(resp.json().get("ok"))
    except Exception:
        return False


def trigger_shohoj_mail_sync(target_email: Optional[str] = None, timeout: float = 0.5) -> bool:
    """Requests an immediate IMAP sync in Shohoj Mail for `target_email` (or all accounts)."""
    try:
        payload = {"email": target_email} if target_email else {}
        resp = requests.post(f"{get_bridge_url()}/api/sync", json=payload, timeout=timeout)
        return resp.ok and bool(resp.json().get("ok"))
    except Exception:
        return False


def fetch_otp_from_shohoj_mail(
    target_email: Optional[str] = None,
    since_ts: Optional[int] = None,
    trigger_sync: bool = False,
    timeout: float = 0.6,
) -> Optional[dict]:
    """
    Queries Shohoj Mail's /api/otp endpoint for the latest OTP / action_link.
    Returns the JSON dict on match (with 'otp_code' or 'action_link'), or None.
    """
    base = get_bridge_url()
    params: dict[str, str | int] = {}
    if target_email:
        params["email"] = target_email.strip()
    if since_ts and since_ts > 0:
        params["since"] = int(since_ts)

    try:
        if trigger_sync and target_email:
            trigger_shohoj_mail_sync(target_email, timeout=min(0.4, timeout))

        resp = requests.get(f"{base}/api/otp", params=params, timeout=timeout)
        if not resp.ok:
            return None
        data = resp.json()
        if data.get("ok") and (data.get("otp_code") or data.get("action_link")):
            return data
    except Exception:
        return None
    return None


def fetch_accounts_from_shohoj_mail(category: Optional[str] = None, timeout: float = 0.8) -> list[dict]:
    """Fetches synced account metadata from Shohoj Mail."""
    params = {"category": category} if category else {}
    try:
        resp = requests.get(f"{get_bridge_url()}/api/accounts", params=params, timeout=timeout)
        if resp.ok:
            data = resp.json()
            if data.get("ok"):
                return list(data.get("accounts") or [])
    except Exception:
        pass
    return []


def push_search_to_shohoj_mail(email_or_query: str, timeout: float = 0.4) -> bool:
    """Pushes an email/query into Shohoj Mail's account searchbox and selects the account if found."""
    clean = (email_or_query or "").strip()
    if not clean:
        return False
    try:
        resp = requests.post(f"{get_bridge_url()}/api/search", json={"email": clean}, timeout=timeout)
        return resp.ok and bool(resp.json().get("ok"))
    except Exception:
        return False

