"""SQLite helpers: the data database (read-only for requests) and the search history database."""
import json
import sqlite3
from contextlib import contextmanager
from datetime import datetime, timezone

import config
from errors import ApiError


def ensure_dirs():
    config.DATA_DIR.mkdir(parents=True, exist_ok=True)
    config.SOURCE_DIR.mkdir(parents=True, exist_ok=True)


def is_loaded():
    return config.DB_FILE.exists()


@contextmanager
def open_data():
    """Read-only connection to the built TRMS database."""
    if not is_loaded():
        raise ApiError("No data loaded yet. Add the Mphasis and client Excel files first.", 409)
    uri = config.DB_FILE.resolve().as_uri() + "?mode=ro"
    conn = sqlite3.connect(uri, uri=True, timeout=5)
    conn.row_factory = sqlite3.Row
    try:
        yield conn
    finally:
        conn.close()


def get_meta():
    if not is_loaded():
        return None
    with open_data() as conn:
        rows = conn.execute("SELECT key, value FROM meta").fetchall()
    meta = {r["key"]: r["value"] for r in rows}
    if "counts" in meta:
        meta["counts"] = json.loads(meta["counts"])
    if "files" in meta:
        meta["files"] = json.loads(meta["files"])
    return meta


# ----------------------------------------------------------------- history
def _hist():
    ensure_dirs()
    conn = sqlite3.connect(config.META_DB)
    conn.execute(
        "CREATE TABLE IF NOT EXISTS history ("
        "id INTEGER PRIMARY KEY AUTOINCREMENT, label TEXT, kind TEXT, params TEXT,"
        "result_count INTEGER, created_at TEXT)"
    )
    return conn


def add_history(label, kind, params, result_count):
    """Remember a search. The same search is moved to the top instead of repeated."""
    key = json.dumps(params, sort_keys=True)
    conn = _hist()
    try:
        conn.execute("DELETE FROM history WHERE params = ?", (key,))
        conn.execute(
            "INSERT INTO history(label, kind, params, result_count, created_at) VALUES (?,?,?,?,?)",
            (label, kind, key, result_count, datetime.now(timezone.utc).isoformat(timespec="seconds")),
        )
        conn.execute(
            "DELETE FROM history WHERE id NOT IN (SELECT id FROM history ORDER BY id DESC LIMIT ?)",
            (config.HISTORY_LIMIT,),
        )
        conn.commit()
    finally:
        conn.close()


def get_history():
    conn = _hist()
    try:
        rows = conn.execute(
            "SELECT id, label, kind, params, result_count, created_at FROM history ORDER BY id DESC LIMIT ?",
            (config.HISTORY_LIMIT,),
        ).fetchall()
    finally:
        conn.close()
    return [
        {"id": r[0], "label": r[1], "kind": r[2], "params": json.loads(r[3]),
         "result_count": r[4], "created_at": r[5]}
        for r in rows
    ]


def clear_history():
    conn = _hist()
    try:
        conn.execute("DELETE FROM history")
        conn.commit()
    finally:
        conn.close()
