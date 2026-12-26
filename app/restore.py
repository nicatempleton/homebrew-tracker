"""Restore all data from a backup made by the Export & Backup dialog.

Two kinds of backup are accepted:

* the full ZIP backup (``data/homebrew.db``, ``export.json`` and ``uploads/``), which brings
  back everything, score sheet files included;
* the JSON data export, which brings back competitions, beers, entries, judge sheets and the
  brewer profile. Score sheet files are not in a JSON export, so a sheet is kept only when its
  file is still in the upload folder.

Either way the rows are checked one by one and written into a new, empty database in a temporary
folder, so nothing but this app's own tables and valid values gets through. Only then is the current database copied aside (``before-restore-<time>.db`` next to
it) and replaced, so a bad file never leaves the app half restored.
"""

from __future__ import annotations

import json
import math
import re
import shutil
import sqlite3
import zipfile
from datetime import date, datetime
from pathlib import Path
from typing import Any, Callable
from urllib.parse import quote

from app import db
from app.logic import (
    ALLOWED_FILE_TYPES,
    AWARDS,
    COMPETITION_MANUAL_STATUSES,
    DELIVERY_METHODS,
    ENTRY_STATUSES,
    PLACES,
    SCORE_SECTIONS,
    detect_magic_mime,
)

# A stored score sheet name is a uuid hex plus an extension; nothing with a path in it.
_STORED_NAME = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{0,127}$")
_ZIP_DB = "data/homebrew.db"
# Refuse archives that would unpack to more than this, so a crafted file can't fill the disk.
MAX_UNPACKED_BYTES = 4 * 1024 * 1024 * 1024
REQUIRED_TABLES = {"competitions", "entries"}
# The tables a backup's rows are read from, parents before children.
ROW_TABLES = ("competitions", "beers", "entries", "judge_scores", "score_sheets")

# What the app itself would store in these columns. Any other column of a table is plain text.
_ID = (1, 2**63 - 1)
_FLAG = (0, 1)
_INTEGERS: dict[str, dict[str, tuple[int, int]]] = {
    "competitions": {
        "id": _ID, "prep_lead_days": (0, 365), "ship_lead_days": (0, 365), "entered": _FLAG,
        "paid": _FLAG, "bottles_per_entry": (0, 50), "judging": _FLAG, "judging_only": _FLAG,
    },
    "beers": {"id": _ID, "bottles_packaged": (0, 10000), "ready_days": (1, 730)},
    "entries": {"id": _ID, "competition_id": _ID, "beer_id": _ID},
    "judge_scores": {"id": _ID, "entry_id": _ID},
    "score_sheets": {"id": _ID, "entry_id": _ID, "size_bytes": (0, 2**63 - 1)},
}
_NUMBERS: dict[str, dict[str, tuple[int, int]]] = {
    "competitions": {"entry_fee": (0, 10000), "shipping_cost": (0, 100000)},
    "entries": {"score": (0, 50)},
    "judge_scores": {**{name: (0, most) for name, most in SCORE_SECTIONS.items()}, "total": (0, 50)},
}
_CHOICES: dict[str, dict[str, tuple[str, ...]]] = {
    "competitions": {
        "delivery_method": DELIVERY_METHODS,
        "manual_status": COMPETITION_MANUAL_STATUSES,
        "archive_mode": db.ARCHIVE_MODES,
    },
    "beers": {"status": db.BEER_STATUSES, "archive_mode": db.ARCHIVE_MODES},
    "entries": {
        "entry_status": ENTRY_STATUSES, "award": AWARDS, "category_place": PLACES, "bos_place": PLACES,
    },
    "score_sheets": {"mime_type": tuple(sorted(set(ALLOWED_FILE_TYPES.values())))},
}


class RestoreError(ValueError):
    """The uploaded file is not a backup this app can restore."""


def _check_database(path: Path) -> dict[str, int]:
    """Make sure the file is a healthy Homebrew Tracker database and count its rows."""
    try:
        conn = sqlite3.connect(f"file:{quote(path.as_posix())}?mode=ro", uri=True)
    except sqlite3.Error as exc:
        raise RestoreError(f"The backup database can't be opened: {exc}") from exc
    try:
        try:
            ok = conn.execute("PRAGMA quick_check").fetchone()[0]
            tables = {r[0] for r in conn.execute("SELECT name FROM sqlite_master WHERE type = 'table'")}
        except sqlite3.DatabaseError as exc:
            raise RestoreError("The backup's database file is not a SQLite database.") from exc
        if ok != "ok":
            raise RestoreError(f"The backup's database is damaged: {ok}")
        missing = REQUIRED_TABLES - tables
        if missing:
            raise RestoreError("The backup's database is not a Homebrew Tracker database.")
        counts = {}
        for table in ("competitions", "beers", "entries"):
            counts[table] = (
                conn.execute(f"SELECT COUNT(*) FROM {table}").fetchone()[0] if table in tables else 0
            )
        return counts
    finally:
        conn.close()


def _columns(conn: sqlite3.Connection, table: str) -> list[str]:
    return [r[1] for r in conn.execute(f"PRAGMA table_info({table})").fetchall()]


def _number(value: Any, low: int, high: int, whole: bool) -> int | float:
    number = float(value)
    if not math.isfinite(number) or (whole and number != int(number)):
        raise ValueError
    # An integer is kept as it is: a large id doesn't survive a trip through float.
    result = int(value if isinstance(value, int) else number) if whole else number
    if not low <= result <= high:
        raise ValueError
    return result


def _iso_date(value: Any) -> str:
    return date.fromisoformat(str(value).strip()).isoformat()


def _clean_value(table: str, column: str, value: Any) -> Any:
    """The value as the app would store it. Raises ValueError or TypeError if it wouldn't."""
    if column in _INTEGERS[table]:
        return _number(value, *_INTEGERS[table][column], whole=True)
    if column in _NUMBERS.get(table, {}):
        return _number(value, *_NUMBERS[table][column], whole=False)
    if not isinstance(value, (str, int, float)):
        raise TypeError
    text = str(value)
    if column in _CHOICES.get(table, {}) and text not in _CHOICES[table][column]:
        raise ValueError
    if table == "competitions":
        if column == "shipping_deadline":
            return _iso_date(text)
        if column == "judging_date":
            return _iso_date(text) if text.strip() else ""
        if column == "my_judging_dates":
            return ",".join(_iso_date(day) for day in text.split(",") if day.strip())
    if column == "stored_filename" and not _STORED_NAME.match(text):
        raise ValueError
    return text


def _insert_rows(conn: sqlite3.Connection, table: str, rows: list[dict[str, Any]]) -> None:
    cols = _columns(conn, table)
    now = db.utc_now_iso()
    for row in rows:
        if not isinstance(row, dict):
            raise RestoreError(f"The backup has a {table} row that isn't an object.")
        data = {}
        for column in cols:
            # A missing value takes the column's default.
            if row.get(column) is None:
                continue
            try:
                data[column] = _clean_value(table, column, row[column])
            except (ValueError, TypeError, OverflowError) as exc:
                raise RestoreError(
                    f"This backup can't be restored: {table} row {row.get('id', '?')} has "
                    f"{str(row[column])[:60]!r} as its {column}, which isn't valid."
                ) from exc
        for stamp in ("created_at", "updated_at", "uploaded_at"):
            if stamp in cols and not data.get(stamp):
                data[stamp] = now
        names = ", ".join(data)
        marks = ", ".join("?" for _ in data)
        try:
            conn.execute(f"INSERT INTO {table} ({names}) VALUES ({marks})", tuple(data.values()))
        except sqlite3.Error as exc:
            raise RestoreError(f"A {table} row in the backup can't be restored: {exc}") from exc


def _build_database(dest: Path, rows: dict[str, list[dict[str, Any]]], profile: Any) -> None:
    """Write checked rows into a new database at ``dest``."""
    db.init_db(dest, vfs="")
    conn = sqlite3.connect(str(dest))
    try:
        conn.execute("PRAGMA foreign_keys = ON")
        for table in ROW_TABLES:
            _insert_rows(conn, table, rows[table])
        if isinstance(profile, dict):
            db.save_profile(
                conn, {str(k): str(v) for k, v in profile.items() if isinstance(v, (str, int, float))}
            )
        conn.commit()
    finally:
        conn.close()


def _set_sheet_type(sheet: dict[str, Any], path: Path) -> dict[str, Any]:
    """The score sheet row with the type its file really has."""
    with path.open("rb") as fh:
        mime_type = detect_magic_mime(fh.read(16))
    if mime_type is None:
        name = str(sheet.get("original_filename") or path.name)[:60]
        raise RestoreError(f"This backup can't be restored: its score sheet {name!r} isn't a PDF, PNG or JPG.")
    return {**sheet, "mime_type": mime_type}


def _list(state: dict[str, Any], key: str) -> list[Any]:
    value = state.get(key, [])
    if not isinstance(value, list):
        raise RestoreError(f'The JSON export\'s "{key}" is not a list.')
    return value


def database_from_json(state: Any, dest: Path, upload_dir: Path) -> None:
    """Build a new database at ``dest`` from a JSON data export."""
    if not isinstance(state, dict) or "competitions" not in state or "entries" not in state:
        raise RestoreError("This JSON file is not a Homebrew Tracker export.")
    comps = _list(state, "competitions")
    beers = _list(state, "beers")
    entries = _list(state, "entries")

    judge_rows: list[dict[str, Any]] = []
    sheet_rows: list[dict[str, Any]] = []
    entry_rows: list[dict[str, Any]] = []
    for entry in entries:
        if not isinstance(entry, dict):
            raise RestoreError("The JSON export has an entry that isn't an object.")
        row = dict(entry)
        # Exports from before category and Best of Show places held only one award.
        if "category_place" not in row and row.get("award"):
            row["category_place"], row["bos_place"] = db.places_from_award(str(row["award"]))
        entry_rows.append(row)
        judge_rows.extend(j for j in entry.get("judge_scores") or [] if isinstance(j, dict))
        for sheet in entry.get("score_sheets") or []:
            if not isinstance(sheet, dict):
                continue
            name = str(sheet.get("stored_filename", ""))
            if _STORED_NAME.match(name) and (upload_dir / name).is_file():
                sheet_rows.append(_set_sheet_type(sheet, upload_dir / name))
    _build_database(
        dest,
        {"competitions": comps, "beers": beers, "entries": entry_rows,
         "judge_scores": judge_rows, "score_sheets": sheet_rows},
        state.get("profile"),
    )
    # Run the upgrade steps again now that the rows are in (links old entries to beers, etc.).
    db.init_db(dest, vfs="")


def database_from_backup(source: Path, dest: Path, sheets: list[Path]) -> list[Path]:
    """Build a new database at ``dest`` from the rows of a ZIP backup's database.

    Returns the score sheet files that belong to a restored entry.
    """
    files = {path.name: path for path in sheets}
    try:
        conn = sqlite3.connect(str(source))
        try:
            # The app has no triggers or views. Drop any, so none runs during the upgrade.
            for kind, name in conn.execute(
                "SELECT type, name FROM sqlite_master WHERE type IN ('trigger', 'view')"
            ).fetchall():
                conn.execute('DROP {} IF EXISTS "{}"'.format(kind.upper(), name.replace('"', '""')))
            conn.commit()
        finally:
            conn.close()
        # Bring an older backup up to this version's schema.
        db.init_db(source, vfs="")
        with db.get_connection(source, vfs="") as conn:
            rows = {t: [dict(r) for r in conn.execute(f"SELECT * FROM {t} ORDER BY id")] for t in ROW_TABLES}
            profile = db.fetch_profile(conn)
    except sqlite3.Error as exc:
        raise RestoreError(f"The backup's database can't be read: {exc}") from exc
    rows["score_sheets"] = [
        _set_sheet_type(s, files[s["stored_filename"]]) if s.get("stored_filename") in files else s
        for s in rows["score_sheets"]
    ]
    _build_database(dest, rows, profile)
    used = {s.get("stored_filename") for s in rows["score_sheets"]}
    return [path for name, path in files.items() if name in used]


def unpack_zip(zip_path: Path, work_dir: Path) -> tuple[Path, list[Path]]:
    """Pull the database and score sheet files out of a ZIP backup."""
    try:
        zf = zipfile.ZipFile(zip_path)
    except zipfile.BadZipFile as exc:
        raise RestoreError("This ZIP file can't be read.") from exc
    with zf:
        infos = zf.infolist()
        if sum(i.file_size for i in infos) > MAX_UNPACKED_BYTES:
            raise RestoreError("This ZIP file is too large to restore.")
        names = {i.filename for i in infos}
        if _ZIP_DB not in names:
            if "export.json" in names:
                raise RestoreError("This ZIP has no database in it. Restore its export.json instead.")
            raise RestoreError("This ZIP is not a Homebrew Tracker backup (no data/homebrew.db in it).")
        db_path = work_dir / "uploaded.db"
        with zf.open(_ZIP_DB) as src, open(db_path, "wb") as dst:
            shutil.copyfileobj(src, dst)
        sheet_dir = work_dir / "uploads"
        sheet_dir.mkdir()
        sheets: list[Path] = []
        for info in infos:
            if info.is_dir() or not info.filename.startswith("uploads/"):
                continue
            name = info.filename[len("uploads/"):]
            if not _STORED_NAME.match(name):
                continue  # skip anything with a path or an odd name
            out = sheet_dir / name
            with zf.open(info) as src, open(out, "wb") as dst:
                shutil.copyfileobj(src, dst)
            sheets.append(out)
    return db_path, sheets


def restore_from_upload(
    upload_path: Path,
    work_dir: Path,
    db_path: Path,
    upload_dir: Path,
    vfs: str,
    check: Callable[[Path], None],
) -> dict[str, Any]:
    """Replace all app data with the backup at ``upload_path``. Returns what was restored.

    ``check`` is given the new database before it goes live and raises if the app can't use it.
    """
    sheets: list[Path] = []
    new_db = work_dir / "restore.db"
    if zipfile.is_zipfile(upload_path):
        uploaded_db, sheets = unpack_zip(upload_path, work_dir)
        _check_database(uploaded_db)
        sheets = database_from_backup(uploaded_db, new_db, sheets)
        kind = "zip"
    else:
        try:
            state = json.loads(upload_path.read_text(encoding="utf-8"))
        except (UnicodeDecodeError, ValueError) as exc:
            raise RestoreError("Choose a .zip backup or a .json export from this app.") from exc
        database_from_json(state, new_db, upload_dir)
        kind = "json"

    counts = _check_database(new_db)
    try:
        check(new_db)
    except Exception as exc:
        raise RestoreError(f"This backup can't be restored, because the app can't show its data: {exc}") from exc

    # Keep the current data next to the database. The copy is made in the temporary folder and
    # then copied as a plain file: writing SQLite straight onto a network share can hang.
    stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
    safety_name = f"before-restore-{stamp}.db"
    if db_path.exists():
        tmp_copy = work_dir / safety_name
        db.create_sqlite_backup(db_path, tmp_copy, vfs)
        shutil.copyfile(tmp_copy, db_path.parent / safety_name)
    else:
        safety_name = ""

    upload_dir.mkdir(parents=True, exist_ok=True)
    added: list[Path] = []
    try:
        for sheet in sheets:
            target = upload_dir / sheet.name
            if not target.exists():
                added.append(target)
            shutil.copyfile(sheet, target)
        with db._DB_LOCK:
            dst = db._open_sqlite(db_path, vfs=vfs)
            src = sqlite3.connect(str(new_db))
            try:
                src.backup(dst)
            finally:
                dst.close()
                src.close()
    except Exception:
        # The current data is still in place, so don't leave the backup's files behind.
        for path in added:
            path.unlink(missing_ok=True)
        raise

    return {
        "restored": True,
        "kind": kind,
        "competitions": counts["competitions"],
        "beers": counts["beers"],
        "entries": counts["entries"],
        "score_sheet_files": len(sheets),
        "previous_copy": safety_name,
    }
