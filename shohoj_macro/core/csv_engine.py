"""
Dynamic CSV Data Engine for Automated Form Filling & Registration
Parses CSV datasets with auto-encoding detection (UTF-8, BOM, Latin-1) and handles {{variable}} templating.
"""

import os
import csv
import re
from typing import Optional, Callable


class CSVDataEngine:
    """Manages CSV dataset loading, row iteration, and variable interpolation."""

    def __init__(self):
        self.filepath: Optional[str] = None
        self.headers: list[str] = []
        self.rows: list[dict[str, str]] = []
        self.current_row_idx: int = 0
        self.is_loaded: bool = False
        self.on_status_change: Optional[Callable[[int, str], None]] = None
        self.source_type: str = "local"
        self.gsheet_client = None

    def clone_for_worker(self, row_idx: int = 0) -> "CSVDataEngine":
        """
        Creates a lightweight data-only copy safe for background threads.
        Strips the on_status_change GUI callback so copy.deepcopy / pickling won't fail
        on bound Tkinter methods.
        """
        import copy
        worker = CSVDataEngine()
        worker.filepath = self.filepath
        worker.headers = list(self.headers)
        worker.rows = [dict(r) for r in self.rows]  # shallow copy of each row dict
        worker.current_row_idx = row_idx
        worker.is_loaded = self.is_loaded
        worker.source_type = self.source_type
        worker.gsheet_client = self.gsheet_client
        worker.on_status_change = None  # Never copy GUI callbacks to worker threads
        return worker

    def __deepcopy__(self, memo):
        """Safe deepcopy that strips the un-picklable GUI callback."""
        worker = CSVDataEngine()
        worker.filepath = self.filepath
        worker.headers = list(self.headers)
        worker.rows = [dict(r) for r in self.rows]
        worker.current_row_idx = self.current_row_idx
        worker.is_loaded = self.is_loaded
        worker.source_type = self.source_type
        worker.gsheet_client = self.gsheet_client
        worker.on_status_change = None  # GUI callbacks cannot be pickled/deepcopied
        memo[id(self)] = worker
        return worker

    def load_file(self, path: str) -> tuple[bool, str]:
        """
        Loads and parses a CSV file with automatic encoding fallback.
        Returns (success: bool, message: str).
        """
        encodings_to_try = ["utf-8-sig", "utf-8", "latin-1", "cp1252"]
        content = None
        used_encoding = ""

        for enc in encodings_to_try:
            try:
                with open(path, "r", encoding=enc) as f:
                    content = f.read()
                    used_encoding = enc
                    break
            except Exception:
                continue

        if content is None:
            return False, f"Failed to read file '{path}' with supported encodings."

        try:
            # Parse CSV content
            lines = content.splitlines()
            reader = csv.reader(lines)
            raw_rows = list(reader)

            if not raw_rows:
                return False, "CSV file is completely empty."

            # Normalize headers (strip whitespace)
            self.headers = [h.strip() for h in raw_rows[0] if h.strip()]
            if not self.headers:
                return False, "No valid column headers found in first row."

            self.rows.clear()
            for r_idx, row in enumerate(raw_rows[1:], start=1):
                if not any(row):  # Skip completely empty rows
                    continue
                row_dict = {}
                for col_idx, col_name in enumerate(self.headers):
                    val = row[col_idx].strip() if col_idx < len(row) else ""
                    row_dict[col_name] = val
                self.rows.append(row_dict)

            self.filepath = path
            self.source_type = "local"
            self.gsheet_client = None
            self.current_row_idx = 0
            self.is_loaded = True
            return True, f"Loaded {len(self.rows)} rows ({len(self.headers)} columns) using {used_encoding}."

        except Exception as e:
            return False, f"CSV parsing error: {e}"

    def load_google_sheet(
        self,
        sheet_url: str,
        credentials_path: str,
        worksheet_name: str = "",
    ) -> tuple[bool, str]:
        """Loads rows from a Google Sheet via Service Account and enables two-way Status sync."""
        from shohoj_macro.core.gsheets_sync import GoogleSheetsClient

        client = GoogleSheetsClient()
        ok, msg, headers, rows = client.connect_and_load(
            sheet_url_or_id=sheet_url,
            credentials_path=credentials_path,
            worksheet_name=worksheet_name,
        )
        if not ok:
            return False, msg

        self.headers = headers
        self.rows = rows
        self.filepath = f"gsheet://{client.spreadsheet_title}/{client.worksheet_title}"
        self.source_type = "gsheets"
        self.gsheet_client = client
        self.current_row_idx = 0
        self.is_loaded = True
        return True, msg

    def clear(self):
        self.filepath = None
        self.headers.clear()
        self.rows.clear()
        self.current_row_idx = 0
        self.is_loaded = False
        self.source_type = "local"
        self.gsheet_client = None

    def get_row_count(self) -> int:
        return len(self.rows)

    def get_headers(self) -> list[str]:
        return list(self.headers)

    def get_row_data(self, row_idx: int) -> dict[str, str]:
        if not self.rows or row_idx < 0 or row_idx >= len(self.rows):
            return {}
        return dict(self.rows[row_idx])

    def interpolate_text(self, template_text: str, row_idx: int) -> str:
        """
        Replaces {{variable}} patterns with row values.
        E.g. "Hello {{first_name}}" -> "Hello John".
        """
        if not template_text or not self.rows:
            return template_text

        row_data = self.get_row_data(row_idx)
        if not row_data:
            return template_text

        import datetime
        try:
            from dateutil import parser as date_parser
        except ImportError:
            date_parser = None

        FIELD_SYNONYMS = {
            "first_name": ["first_name", "firstname", "first", "fname", "forename", "givenname", "given_name", "firstn"],
            "last_name": ["last_name", "lastname", "last", "lname", "surname", "familyname", "family_name"],
            "email": ["email", "emailaddress", "email_address", "e_mail", "mail", "username"],
            "mobile": ["mobile", "mobilenumber", "mobile_number", "phone", "phonenumber", "phone_number", "telephone", "tel", "cell", "cellphone"],
            "city": ["city", "town", "town_city", "towncity", "city_town"],
            "title": ["title", "salutation", "prefix"],
            "address_1": ["address_1", "address1", "address", "addressline1", "address_line_1", "street"],
        }

        def _norm_key(s: str) -> str:
            return re.sub(r"[^a-z0-9]", "", (s or "").lower())

        def _get_case_insensitive_val(key: str) -> Optional[str]:
            if key in row_data and row_data[key] is not None and str(row_data[key]).strip() != "":
                val = str(row_data[key]).strip()
                return _normalize_field_val(key, val)
                
            norm_target = _norm_key(key)
            for k, v in row_data.items():
                if k and _norm_key(k) == norm_target:
                    if v is not None and str(v).strip() != "":
                        val = str(v).strip()
                        return _normalize_field_val(key, val)

            # Synonym lookup
            target_category = None
            for cat, aliases in FIELD_SYNONYMS.items():
                if norm_target == _norm_key(cat) or norm_target in [_norm_key(a) for a in aliases]:
                    target_category = cat
                    break

            if target_category:
                for alias in FIELD_SYNONYMS[target_category]:
                    norm_alias = _norm_key(alias)
                    for k, v in row_data.items():
                        if k and _norm_key(k) == norm_alias:
                            if v is not None and str(v).strip() != "":
                                val = str(v).strip()
                                return _normalize_field_val(key, val)

                # Fallback to NameSplitter for first/last name if Full Name exists
                if target_category in ("first_name", "last_name"):
                    from shohoj_macro.core.name_splitter import NameSplitter
                    for name_key in ["name", "fullname", "full_name", "customername", "customer_name", "contactname", "contact_name"]:
                        for k, v in row_data.items():
                            if k and _norm_key(k) == _norm_key(name_key):
                                if v is not None and str(v).strip() != "":
                                    fname, lname = NameSplitter.split(str(v).strip())
                                    if target_category == "first_name" and fname:
                                        return fname
                                    elif target_category == "last_name" and lname:
                                        return lname

                # Fallback for First Name derived from Email when First Name cell is blank
                if target_category == "first_name":
                    email_val = _get_case_insensitive_val("email")
                    if email_val and "@" in email_val:
                        local = email_val.split("@", 1)[0]
                        local_alpha = re.sub(r"\d+$", "", local)
                        lname_val = (_get_case_insensitive_val("last_name") or "").lower()
                        if lname_val and lname_val in local_alpha.lower():
                            remainder = re.sub(re.escape(lname_val), "", local_alpha, flags=re.IGNORECASE)
                            parts = [p for p in re.split(r"[^a-zA-Z]+", remainder) if p]
                            if parts:
                                return parts[0].capitalize()
                        parts = [p for p in re.split(r"[^a-zA-Z]+", local_alpha) if p]
                        if parts:
                            return parts[0].capitalize()

                # Fallback for Title inferred from Gender
                if target_category == "title" or norm_target == "title":
                    g_val = _get_case_insensitive_val("gender")
                    if g_val:
                        g_clean = str(g_val).strip().lower()
                        if g_clean in ("male", "m", "man"):
                            return "Mr"
                        elif g_clean in ("female", "f", "woman"):
                            return "Ms"

                # Fallback for City extracted from Address / Address_1
                # Handles both "148 Victoria Road, London" -> "London"
                # and "14 Queen Street, Cardiff, CF10 2BU" -> "Cardiff"
                if target_category == "city" or norm_target == "city":
                    raw_addr = None
                    for addr_key in ["address_1", "address1", "address"]:
                        for k, v in row_data.items():
                            if k and k.lower().replace(" ", "").replace("_", "").replace("-", "") == addr_key.replace("_", ""):
                                if v is not None and str(v).strip() != "":
                                    raw_addr = str(v).strip()
                                    break
                        if raw_addr:
                            break
                    if raw_addr and "," in raw_addr:
                        parts = [p.strip() for p in raw_addr.split(",") if p.strip()]
                        if len(parts) >= 3:
                            last_part = parts[-1]
                            row_postcode = _get_case_insensitive_val("postcode") or ""
                            is_uk_postcode = bool(re.match(r"^[A-Z]{1,2}\d[A-Z\d]?\s*\d[A-Z]{2}$", last_part.upper()))
                            if (row_postcode and last_part.upper() == row_postcode.upper()) or is_uk_postcode:
                                return parts[-2]
                        if len(parts) >= 2:
                            return parts[-1]

            return None

        def _normalize_field_val(key: str, val: str) -> str:
            norm_k = key.lower().replace(" ", "").replace("_", "").replace("-", "")
            # If this is a mobile/phone field and it's a 10-digit UK number starting with 7, prefix with 0
            is_mobile = any(m in norm_k for m in ["mobile", "phone", "tel", "cell"])
            if is_mobile:
                digits_only = re.sub(r"\D", "", val)
                if len(digits_only) == 10 and digits_only.startswith("7"):
                    return f"0{digits_only}"
            # Strip apostrophes and quotes for Azure AD B2C / directory name regex compliance
            is_name = any(n in norm_k for n in ["name", "fname", "lname", "first", "last", "surname"])
            if is_name and isinstance(val, str):
                val = re.sub(r"['\"`]", "", val)
            # Strip trailing periods on Title (e.g. "Mr." -> "Mr", "Ms." -> "Ms")
            if norm_k in ["title", "salutation", "prefix"] and isinstance(val, str):
                return val.rstrip(".")
            # When {{Address_1}} is resolved from a full comma-separated Address column, extract street line
            if norm_k in ["address1", "addressline1"] and "," in val:
                return val.split(",")[0].strip()
            # Country normalization (UK / GB -> United Kingdom, US / USA -> United States)
            is_country = any(c in norm_k for c in ["country", "nation"])
            if is_country and isinstance(val, str):
                v_clean = val.strip().upper()
                if v_clean in ["UK", "GB", "GREAT BRITAIN", "ENGLAND", "WALES", "SCOTLAND", "NORTHERN IRELAND"]:
                    return "United Kingdom"
                elif v_clean in ["US", "USA", "AMERICA"]:
                    return "United States"
            return val

        def _replacer(match):
            full_var = match.group(1).strip()
            
            # Check for formatting pipeline or fallback (e.g. {{Birthday|MM/DD/YYYY}} or {{Country|United Kingdom}})
            if "|" in full_var:
                var_name, fmt = full_var.split("|", 1)
                var_name = var_name.strip()
                fmt = fmt.strip()
                
                raw_val = _get_case_insensitive_val(var_name)
                if not raw_val:
                    # If fmt looks like a date format (contains YYYY, YY, MM, DD), return ""
                    if any(c in fmt for c in ["YYYY", "YY", "MM", "DD"]):
                        return ""
                    # Otherwise, treat fmt as fallback default value
                    return fmt
                    
                try:
                    parsed_date = None
                    if date_parser:
                        try:
                            parsed_date = date_parser.parse(raw_val)
                        except Exception:
                            pass
                    if not parsed_date:
                        date_str = raw_val.strip()
                        for df in ["%Y-%m-%d", "%m/%d/%Y", "%d/%m/%Y", "%Y/%m/%d", "%d-%m-%Y", "%m-%d-%Y", "%d.%m.%Y", "%Y.%m.%d"]:
                            try:
                                parsed_date = datetime.datetime.strptime(date_str, df)
                                break
                            except ValueError:
                                continue
                    if parsed_date:
                        d = parsed_date.day
                        m = parsed_date.month
                        y = parsed_date.year
                        out = fmt
                        out = out.replace("YYYY", str(y)).replace("YY", f"{y%100:02d}")
                        out = out.replace("Month", parsed_date.strftime("%B")).replace("Mon", parsed_date.strftime("%b"))
                        out = out.replace("MM", f"{m:02d}").replace("M", str(m))
                        out = out.replace("DD", f"{d:02d}").replace("D", str(d))
                        return out
                except Exception:
                    pass
                return raw_val
            else:
                var_name = full_var

            val = _get_case_insensitive_val(var_name)
            return val if val is not None else match.group(0)

        return re.sub(r"\{\{([^}]+)\}\}", _replacer, template_text)

    def mark_row_status(self, row_idx: int, status_col: str, status: str):
        """
        Logs the status in memory, updates CSV file on disk, and triggers UI update.
        Fills existing 'Status' column, or the last blank cell of the row, or appends a 'Status' column.
        """
        if 0 <= row_idx < len(self.rows):
            self.rows[row_idx]['_macro_status'] = status
            
            status_header = None
            if status_col and status_col in self.headers:
                status_header = status_col
            elif "Status" in self.headers:
                status_header = "Status"
            else:
                # Check if the last column of this row is empty; if so, write into that blank cell
                if self.headers and self.rows[row_idx].get(self.headers[-1], "") == "":
                    status_header = self.headers[-1]
                else:
                    status_header = "Status"
                    self.headers.append(status_header)
            
            self.rows[row_idx][status_header] = status

            # Two-way sync back to Google Sheets if connected
            if self.gsheet_client is not None:
                self.gsheet_client.update_row_status(row_idx, status_header, status)
            # Save back to CSV file if local filepath exists
            elif self.filepath and os.path.exists(self.filepath):
                try:
                    with open(self.filepath, "w", newline="", encoding="utf-8-sig") as f:
                        writer = csv.writer(f)
                        writer.writerow(self.headers)
                        for r in self.rows:
                            row_vals = [r.get(h, "") for h in self.headers]
                            writer.writerow(row_vals)
                except Exception as e:
                    print(f"[CSVDataEngine] Failed to save updated status to disk: {e}")

            if self.on_status_change:
                self.on_status_change(row_idx, status)

    def extract_variables(self, text: str) -> list[str]:
        """Extracts all {{variable}} names found in text."""
        return [m.strip() for m in re.findall(r"\{\{([^}]+)\}\}", text)]

    def validate_variables(self, text: str) -> list[str]:
        """Returns any variable names present in text that do NOT exist in CSV headers."""
        if not self.is_loaded:
            return self.extract_variables(text)
        vars_in_text = self.extract_variables(text)
        return [v for v in vars_in_text if v not in self.headers]

    # Backward compatibility alias
    load_csv = load_file
