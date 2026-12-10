import os
import tempfile
import unittest
from unittest.mock import MagicMock, patch

from shohoj_macro.core.csv_engine import CSVDataEngine
from shohoj_macro.core.gsheets_sync import (
    GoogleSheetsClient,
    extract_gid,
    extract_spreadsheet_id,
)


class TestGoogleSheetsSync(unittest.TestCase):
    def test_extract_spreadsheet_id_and_gid(self):
        url = "https://docs.google.com/spreadsheets/d/1AbC_dEf23456-xyz/edit#gid=987654"
        self.assertEqual(extract_spreadsheet_id(url), "1AbC_dEf23456-xyz")
        self.assertEqual(extract_gid(url), 987654)
        self.assertEqual(extract_spreadsheet_id("1AbC_dEf23456-xyz"), "1AbC_dEf23456-xyz")
        self.assertIsNone(extract_gid("1AbC_dEf23456-xyz"))

    def test_csv_engine_load_and_two_way_status_sync(self):
        mock_ws = MagicMock()
        mock_ws.title = "Sheet1"
        mock_ws.get_all_values.return_value = [
            ["Username", "Password", "DOB", "First Name", "Last Name"],
            ["agnes@outlook.com", "Arsfc@1995", "1995-10-06", "Korie", "Agnes"],
            ["dewight@outlook.com", "Arsfc@1988", "1988-03-14", "Dewight", "Larrisa"],
        ]

        mock_ss = MagicMock()
        mock_ss.title = "Arsenal Accounts"
        mock_ss.sheet1 = mock_ws

        mock_gc = MagicMock()
        mock_gc.open_by_key.return_value = mock_ss

        with tempfile.NamedTemporaryFile(mode="w", suffix=".json", delete=False) as tf:
            tf.write('{"client_email": "bot@project.iam.gserviceaccount.com"}')
            creds_path = tf.name

        try:
            with patch("gspread.authorize", return_value=mock_gc), patch(
                "google.oauth2.service_account.Credentials.from_service_account_file",
                return_value=MagicMock(),
            ):
                eng = CSVDataEngine()
                ok, msg = eng.load_google_sheet(
                    "https://docs.google.com/spreadsheets/d/SHEET_ID_123/edit",
                    creds_path,
                )
                self.assertTrue(ok, msg)
                self.assertEqual(eng.source_type, "gsheets")
                self.assertEqual(eng.get_row_count(), 2)
                # Does NOT overwrite or add headers on the Google Sheet
                mock_ws.update_cell.assert_not_called()

                # Clone for worker; IN PROGRESS / NO BROWSER should NOT write or format sheet
                worker = eng.clone_for_worker(1)
                self.assertEqual(worker.source_type, "gsheets")
                worker.mark_row_status(1, "Status", "IN PROGRESS")
                worker.mark_row_status(1, "Status", "❌ NO BROWSER")
                mock_ws.update_cell.assert_not_called()
                mock_ws.format.assert_not_called()

                # Complete status should only mark the row green (no update_cell text write)
                worker.mark_row_status(1, "Status", "Complete")
                mock_ws.update_cell.assert_not_called()
                mock_ws.format.assert_any_call(
                    "A3:E3",
                    {"backgroundColor": {"red": 0.718, "green": 0.882, "blue": 0.804}},
                )
                self.assertEqual(worker.rows[1]["Status"], "Complete")
        finally:
            if os.path.exists(creds_path):
                os.remove(creds_path)

    def test_missing_credentials_file_returns_error(self):
        client = GoogleSheetsClient()
        ok, msg, headers, rows = client.connect_and_load(
            "https://docs.google.com/spreadsheets/d/ABC/edit",
            "C:/nonexistent/creds.json",
        )
        self.assertFalse(ok)
        self.assertIn("not found", msg)
        self.assertEqual(headers, [])
        self.assertEqual(rows, [])


if __name__ == "__main__":
    unittest.main()

