"""
Two-way Google Sheets Sync Client for Shohoj Macro.
Authenticates via a Google Service Account JSON key, loads sheet rows into
CSVDataEngine format, and writes live Status updates back to the sheet.
"""

import json
import os
import re
import threading
from typing import Optional

SCOPES = [
    "https://www.googleapis.com/auth/spreadsheets",
    "https://www.googleapis.com/auth/drive.readonly",
]


def extract_spreadsheet_id(sheet_url_or_id: str) -> str:
    """Extracts the Google Spreadsheet ID from a full URL or returns the raw ID."""
    val = (sheet_url_or_id or "").strip()
    match = re.search(r"/spreadsheets/d/([a-zA-Z0-9-_]+)", val)
    if match:
        return match.group(1)
    return val


def extract_gid(sheet_url_or_id: str) -> Optional[int]:
    """Extracts the numeric worksheet gid from a Google Sheets URL if present."""
    match = re.search(r"[#&?]gid=(\d+)", sheet_url_or_id or "")
    if match:
        return int(match.group(1))
    return None


def read_service_account_email(credentials_path: str) -> str:
    """Returns the client_email from a Service Account JSON file, or empty string."""
    try:
        with open(credentials_path, "r", encoding="utf-8") as f:
            data = json.load(f)
        return str(data.get("client_email", "")).strip()
    except Exception:
        return ""


class GoogleSheetsClient:
    """Thread-safe Google Sheets reader and live Status writer."""

    def __init__(self):
        self._lock = threading.Lock()
        self._worksheet = None
        self.spreadsheet_id: str = ""
        self.spreadsheet_title: str = ""
        self.worksheet_title: str = ""
        self.sheet_url: str = ""
        self.credentials_path: str = ""
        self.headers: list[str] = []
        self._status_col_idx: Optional[int] = None  # 1-based column index
        self._row_sheet_numbers: list[int] = []  # Exact 1-based sheet row per loaded row

    def connect_and_load(
        self,
        sheet_url_or_id: str,
        credentials_path: str,
        worksheet_name: str = "",
    ) -> tuple[bool, str, list[str], list[dict[str, str]]]:
        """
        Connects to Google Sheets using a Service Account JSON key and loads all rows.
        Returns (ok, message, headers, rows).
        """
        creds_path = (credentials_path or "").strip()
        if not creds_path or not os.path.isfile(creds_path):
            return False, "Service Account JSON file not found.", [], []

        spreadsheet_id = extract_spreadsheet_id(sheet_url_or_id)
        if not spreadsheet_id:
            return False, "Please provide a valid Google Sheet URL or Spreadsheet ID.", [], []

        try:
            import gspread
            from google.oauth2.service_account import Credentials
        except ImportError:
            return (
                False,
                "Missing dependencies: run 'pip install gspread google-auth'.",
                [],
                [],
            )

        try:
            creds = Credentials.from_service_account_file(creds_path, scopes=SCOPES)
            gc = gspread.authorize(creds)
            spreadsheet = gc.open_by_key(spreadsheet_id)
        except Exception as e:
            sa_email = read_service_account_email(creds_path)
            hint = f" Make sure the sheet is shared as Editor with {sa_email}." if sa_email else ""
            return False, f"Failed to open Google Sheet: {e}.{hint}", [], []

        try:
            ws = None
            ws_name = (worksheet_name or "").strip()
            if ws_name:
                ws = spreadsheet.worksheet(ws_name)
            else:
                gid = extract_gid(sheet_url_or_id)
                if gid is not None:
                    ws = spreadsheet.get_worksheet_by_id(gid)
                if ws is None:
                    ws = spreadsheet.sheet1
        except Exception as e:
            return False, f"Worksheet not found: {e}", [], []

        try:
            raw_rows = ws.get_all_values()
        except Exception as e:
            return False, f"Failed to read Google Sheet rows: {e}", [], []

        if not raw_rows:
            return False, "Google Sheet tab is completely empty.", [], []

        raw_headers = [h.strip() for h in raw_rows[0]]
        while raw_headers and not raw_headers[-1]:
            raw_headers.pop()
        if not any(raw_headers):
            return False, "No valid column headers found in row 1.", [], []

        headers = [h if h else f"Column_{i + 1}" for i, h in enumerate(raw_headers)]

        rows: list[dict[str, str]] = []
        row_sheet_numbers: list[int] = []
        for sheet_row_num, row in enumerate(raw_rows[1:], start=2):
            if not any(str(cell).strip() for cell in row):
                continue
            row_dict = {}
            for col_idx, col_name in enumerate(headers):
                row_dict[col_name] = row[col_idx].strip() if col_idx < len(row) else ""
            rows.append(row_dict)
            row_sheet_numbers.append(sheet_row_num)

        status_col_idx = self._find_status_col_idx(headers)
        if status_col_idx is None:
            for r in rows:
                r["Status"] = ""

        with self._lock:
            self._worksheet = ws
            self.spreadsheet_id = spreadsheet_id
            self.spreadsheet_title = spreadsheet.title
            self.worksheet_title = ws.title
            self.sheet_url = sheet_url_or_id.strip()
            self.credentials_path = creds_path
            self.headers = list(headers)
            self._status_col_idx = status_col_idx
            self._row_sheet_numbers = row_sheet_numbers

        return (
            True,
            f"Connected to '{spreadsheet.title}' ({ws.title}) — {len(rows)} rows.",
            headers,
            rows,
        )

    @staticmethod
    def _find_status_col_idx(headers: list[str]) -> Optional[int]:
        for idx, h in enumerate(headers, start=1):
            if h.strip().lower() == "status":
                return idx
        return None

    def update_row_status(self, row_idx: int, status_col: str, status: str) -> bool:
        """
        Applies green row highlight on Google Sheets when a row is completed.
        Does NOT overwrite any cell text in Google Sheets.
        """
        with self._lock:
            if self._worksheet is None:
                return False

            s_upper = (status or "").strip().upper()
            if not s_upper or s_upper in ("IN PROGRESS", "PENDING"):
                return True
            if s_upper.startswith("❌") or any(k in s_upper for k in ("ERROR", "ABORTED", "STOPPED", "NO BROWSER")):
                return True

            try:
                # Row 1 is headers; use exact tracked sheet row (fallback row_idx + 2).
                sheet_row = (
                    self._row_sheet_numbers[row_idx]
                    if 0 <= row_idx < len(self._row_sheet_numbers)
                    else row_idx + 2
                )
                end_col = max(1, len(self.headers), self._status_col_idx or 1)
                self._format_status_cell(sheet_row, end_col, status)
                return True
            except Exception as e:
                print(f"[GoogleSheetsClient] Failed to sync row {row_idx + 1} highlight: {e}")
                return False

    def _format_status_cell(self, sheet_row: int, col_idx: int, status: str) -> None:
        """Applies green fill across the full completed row in Google Sheets."""
        try:
            from gspread.utils import rowcol_to_a1

            end_col = max(1, col_idx, len(self.headers))
            end_a1 = rowcol_to_a1(sheet_row, end_col)
            row_range = f"A{sheet_row}:{end_a1}"
            bg = {"red": 0.718, "green": 0.882, "blue": 0.804}
            self._worksheet.format(row_range, {"backgroundColor": bg})
        except Exception as e:
            print(f"[GoogleSheetsClient] Failed to format row {sheet_row}: {e}")

