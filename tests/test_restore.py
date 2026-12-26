"""Restore from a ZIP backup or JSON export (needs fastapi and httpx)."""

from __future__ import annotations

import io
import json
import sqlite3
import tempfile
import unittest
import zipfile
from pathlib import Path
from unittest import mock

try:
    from fastapi.testclient import TestClient

    from app import restore
    from app.config import Settings
    from app.main import create_app
except (ImportError, RuntimeError) as exc:
    raise unittest.SkipTest(f"API test dependencies missing: {exc}") from exc

PDF = b"%PDF-1.4\n%test sheet\n"


class TestRestore(unittest.TestCase):
    def setUp(self) -> None:
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.db_path = self.root / "data" / "hb.db"
        self.upload_dir = self.root / "uploads"
        settings = Settings(self.db_path, self.upload_dir, 1, "America/Los_Angeles")
        client = TestClient(create_app(settings))
        self.client = client.__enter__()
        self.addCleanup(client.__exit__, None, None, None)

    def _seed(self) -> int:
        comp = self.client.post(
            "/api/competitions",
            json={"name": "Cup", "shipping_deadline": "2027-02-12", "entry_fee": 12, "bottles_per_entry": 2},
        ).json()
        entry = self.client.post(
            "/api/entries", json={"competition_id": comp["id"], "beer_name": "Pils", "bjcp_style": "5D"}
        ).json()
        self.client.put(
            f"/api/entries/{entry['id']}",
            json={
                "competition_id": comp["id"],
                "beer_name": "Pils",
                "bjcp_style": "5D",
                "score": 41,
                "category_place": "1st",
                "judge_scores": [{"judge_name": "A", "aroma": 10, "appearance": 3, "flavor": 17, "mouthfeel": 4, "overall": 8}],
            },
        )
        res = self.client.post(
            f"/api/entries/{entry['id']}/score-sheets",
            files=[("files", ("sheet.pdf", PDF, "application/pdf"))],
        )
        self.assertEqual(res.status_code, 201, res.text)
        return entry["id"]

    def _restore(self, name: str, content: bytes):
        return self.client.post("/api/restore", files={"file": (name, content, "application/octet-stream")})

    def test_zip_backup_round_trip(self) -> None:
        self._seed()
        before = self.client.get("/api/dashboard").json()
        backup = self.client.get("/api/backup").content
        stored = before["entries"][0]["score_sheets"][0]["stored_filename"]

        # Change everything, and lose the score sheet file.
        self.client.delete(f"/api/competitions/{before['competitions'][0]['id']}")
        self.client.post("/api/competitions", json={"name": "Other", "shipping_deadline": "2027-05-01"})
        (self.upload_dir / stored).unlink(missing_ok=True)

        res = self._restore("backup.zip", backup)
        self.assertEqual(res.status_code, 200, res.text)
        body = res.json()
        self.assertEqual((body["kind"], body["competitions"], body["entries"], body["score_sheet_files"]), ("zip", 1, 1, 1))
        self.assertTrue((self.db_path.parent / body["previous_copy"]).is_file())

        after = self.client.get("/api/dashboard").json()
        self.assertEqual([c["name"] for c in after["competitions"]], ["Cup"])
        entry = after["entries"][0]
        self.assertEqual((entry["score"], entry["category_place"]), (41, "1st"))
        self.assertEqual(len(entry["judge_scores"]), 1)
        self.assertEqual((self.upload_dir / stored).read_bytes(), PDF)
        sheet = self.client.get(entry["score_sheets"][0]["view_url"])
        self.assertEqual(sheet.status_code, 200)

    def test_json_export_round_trip(self) -> None:
        self._seed()
        before = self.client.get("/api/dashboard").json()
        export = self.client.get("/api/export/json").content
        stored = before["entries"][0]["score_sheets"][0]["stored_filename"]
        self.client.delete(f"/api/competitions/{before['competitions'][0]['id']}")
        self.client.delete("/api/beers")
        # Deleting removed the sheet file. Without it the sheet row is left out...
        res = self._restore("export.json", export)
        self.assertEqual(res.status_code, 200, res.text)
        self.assertEqual(self.client.get("/api/dashboard").json()["entries"][0]["score_sheets"], [])
        # ...and with the file back in uploads, the row comes back too.
        (self.upload_dir / stored).write_bytes(PDF)

        res = self._restore("export.json", export)
        self.assertEqual(res.status_code, 200, res.text)
        self.assertEqual(res.json()["kind"], "json")
        after = self.client.get("/api/dashboard").json()
        self.assertEqual(len(after["competitions"]), 1)
        self.assertEqual(after["competitions"][0]["entry_fee"], 12)
        self.assertEqual(len(after["beers"]), 1)
        entry = after["entries"][0]
        self.assertEqual(entry["beer_id"], after["beers"][0]["id"])
        self.assertEqual(len(entry["judge_scores"]), 1)
        self.assertEqual(len(entry["score_sheets"]), 1)

    def test_bad_files_change_nothing(self) -> None:
        self._seed()
        cases = [
            ("notes.txt", b"hello"),
            ("x.json", json.dumps({"hello": 1}).encode()),
        ]
        buf = io.BytesIO()
        with zipfile.ZipFile(buf, "w") as zf:
            zf.writestr("readme.txt", "no database")
        cases.append(("x.zip", buf.getvalue()))
        buf = io.BytesIO()
        with zipfile.ZipFile(buf, "w") as zf:
            zf.writestr("data/homebrew.db", b"not sqlite at all" * 100)
        cases.append(("y.zip", buf.getvalue()))
        for name, content in cases:
            with self.subTest(name=name):
                res = self._restore(name, content)
                self.assertEqual(res.status_code, 400, res.text)
        self.assertEqual(len(self.client.get("/api/competitions").json()), 1)
        self.assertEqual(list(self.db_path.parent.glob("before-restore-*")), [])

    def _edited_backup(self, sql: str, sheet: bytes = PDF) -> bytes:
        """The current data as a ZIP backup, after running sql on its database."""
        out = io.BytesIO()
        with zipfile.ZipFile(io.BytesIO(self.client.get("/api/backup").content)) as src:
            work = self.root / "edited.db"
            work.write_bytes(src.read("data/homebrew.db"))
            conn = sqlite3.connect(work)
            conn.executescript(sql)
            conn.close()
            with zipfile.ZipFile(out, "w") as dst:
                dst.write(work, "data/homebrew.db")
                for name in src.namelist():
                    if name.startswith("uploads/"):
                        dst.writestr(name, sheet)
        return out.getvalue()

    def test_score_sheets_must_be_pdf_or_image(self) -> None:
        self._seed()
        html = b"<script>alert(1)</script>"
        res = self._restore("b.zip", self._edited_backup("UPDATE score_sheets SET mime_type = 'text/html'", html))
        self.assertEqual(res.status_code, 400, res.text)
        # A wrong type on record gives way to what the file really is.
        res = self._restore("b.zip", self._edited_backup("UPDATE score_sheets SET mime_type = 'text/html'"))
        self.assertEqual(res.status_code, 200, res.text)
        sheet = self.client.get("/api/dashboard").json()["entries"][0]["score_sheets"][0]
        self.assertEqual(sheet["mime_type"], "application/pdf")
        # HTML already in the upload folder is only ever downloaded.
        (self.upload_dir / sheet["stored_filename"]).write_bytes(html)
        res = self.client.get(sheet["view_url"])
        self.assertEqual(res.headers["content-type"], "application/octet-stream")
        self.assertTrue(res.headers["content-disposition"].startswith("attachment"))

    def test_score_sheet_name_cannot_point_at_another_file(self) -> None:
        self._seed()
        secret = self.root / "secret.txt"
        secret.write_text("secret")
        sql = f"UPDATE score_sheets SET stored_filename = '{secret}'"
        self.assertEqual(self._restore("b.zip", self._edited_backup(sql)).status_code, 400)
        # Nor does the backup follow such a name if a database already has one.
        conn = sqlite3.connect(self.db_path)
        conn.executescript(sql)
        conn.close()
        with zipfile.ZipFile(io.BytesIO(self.client.get("/api/backup").content)) as zf:
            self.assertEqual(sorted(zf.namelist()), ["data/homebrew.db", "export.json"])

    def test_invalid_values_are_refused(self) -> None:
        self._seed()
        export = self.client.get("/api/export/json").json()
        for table, field, value in (
            ("competitions", "entry_fee", "oops"),
            ("competitions", "shipping_deadline", "soon"),
            ("competitions", "prep_lead_days", 10**12),
            ("competitions", "manual_status", "gone"),
            ("competitions", "my_judging_dates", "2027-01-01,x"),
            ("beers", "ready_days", 1.5),
            ("entries", "score", float("nan")),
            ("entries", "judge_notes", ["x"]),
            ("entries", "competition_id", 999),
            # Valid on its own, but the calendar can't go past the last day there is.
            ("competitions", "shipping_deadline", "9999-12-31"),
        ):
            with self.subTest(field=field, value=value):
                bad = json.loads(json.dumps(export))
                bad[table][0][field] = value
                res = self._restore("x.json", json.dumps(bad).encode())
                self.assertEqual(res.status_code, 400, res.text)
        for sql in (
            "UPDATE competitions SET entry_fee = 'oops'",
            "UPDATE beers SET name = x'ff00'",
            "UPDATE entries SET score = 9e999",
        ):
            with self.subTest(sql=sql):
                self.assertEqual(self._restore("b.zip", self._edited_backup(sql)).status_code, 400)
        self.assertEqual(self.client.get("/api/dashboard").json()["entries"][0]["score"], 41)
        self.assertEqual(list(self.db_path.parent.glob("before-restore-*")), [])

    def test_only_the_apps_own_tables_are_restored(self) -> None:
        self._seed()
        res = self._restore("b.zip", self._edited_backup(
            "CREATE TABLE extra (x); CREATE VIEW peek AS SELECT * FROM beers;"
            "CREATE TRIGGER wipe AFTER INSERT ON beers BEGIN DELETE FROM competitions; END;"
        ))
        self.assertEqual(res.status_code, 200, res.text)
        conn = sqlite3.connect(self.db_path)
        names = {r[0] for r in conn.execute("SELECT name FROM sqlite_master")}
        conn.close()
        self.assertFalse(names & {"extra", "peek", "wipe"})
        self.assertEqual(len(self.client.get("/api/competitions").json()), 1)

    def test_backup_from_before_beers_keeps_brewing_status(self) -> None:
        self._seed()
        res = self._restore("b.zip", self._edited_backup(
            "DROP INDEX idx_entries_beer_id; ALTER TABLE entries DROP COLUMN beer_id; DROP TABLE beers;"
            "UPDATE entries SET entry_status = 'Conditioning';"
        ))
        self.assertEqual(res.status_code, 200, res.text)
        self.assertEqual(self.client.get("/api/beers").json()[0]["status"], "Conditioning")

    def test_failed_swap_leaves_no_files_behind(self) -> None:
        self._seed()
        backup = self.client.get("/api/backup").content
        self.client.delete("/api/beers")
        self.assertEqual(list(self.upload_dir.iterdir()), [])
        copied: list[int] = []
        real_open = restore.db._open_sqlite

        def fail_the_swap(path: Path, vfs: str = ""):
            # Once the files are copied, the next database opened is the live one to replace.
            if any(self.upload_dir.iterdir()):
                copied.append(1)
                raise sqlite3.OperationalError("disk full")
            return real_open(path, vfs=vfs)

        with (
            mock.patch.object(restore.db, "_open_sqlite", side_effect=fail_the_swap),
            self.assertRaises(sqlite3.OperationalError),
        ):
            self._restore("b.zip", backup)
        self.assertEqual(copied, [1])
        self.assertEqual(list(self.upload_dir.iterdir()), [])

    def test_zip_paths_cannot_escape_uploads(self) -> None:
        backup = self.client.get("/api/backup").content
        buf = io.BytesIO()
        with zipfile.ZipFile(io.BytesIO(backup)) as src, zipfile.ZipFile(buf, "w") as dst:
            for info in src.infolist():
                dst.writestr(info, src.read(info))
            dst.writestr("uploads/../../evil.txt", "x")
            dst.writestr("uploads/sub/evil.txt", "x")
        res = self._restore("b.zip", buf.getvalue())
        self.assertEqual(res.status_code, 200, res.text)
        self.assertFalse((self.root / "evil.txt").exists())
        self.assertFalse((self.upload_dir / "sub").exists())


if __name__ == "__main__":
    unittest.main()
