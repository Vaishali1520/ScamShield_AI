"""SQLite helpers: connection handling, schema creation and queries."""
import json
import sqlite3
from datetime import datetime, timedelta, timezone

from flask import current_app, g

SCHEMA = """
CREATE TABLE IF NOT EXISTS scans (
    id           INTEGER PRIMARY KEY AUTOINCREMENT,
    scan_type    TEXT NOT NULL CHECK (scan_type IN ('message','url','screenshot','qr')),
    input_text   TEXT NOT NULL,
    verdict      TEXT NOT NULL CHECK (verdict IN ('safe','suspicious','scam','not_analyzed')),
    summary      TEXT NOT NULL,
    details_json TEXT NOT NULL DEFAULT '{}',
    is_demo      INTEGER NOT NULL DEFAULT 1,
    created_at   TEXT NOT NULL,
    confidence       REAL,
    model_prediction TEXT,
    model_id         TEXT
);
CREATE INDEX IF NOT EXISTS idx_scans_created ON scans (created_at DESC);
CREATE INDEX IF NOT EXISTS idx_scans_type ON scans (scan_type);
CREATE INDEX IF NOT EXISTS idx_scans_verdict ON scans (verdict);
"""

VERDICTS = ("safe", "suspicious", "scam", "not_analyzed")
SCAN_TYPES = ("message", "url", "screenshot", "qr")


def get_db() -> sqlite3.Connection:
    if "db" not in g:
        # timeout waits briefly if another request is saving at the same moment.
        g.db = sqlite3.connect(current_app.config["DATABASE"], timeout=10)
        g.db.row_factory = sqlite3.Row
    return g.db


def close_db(_exc=None) -> None:
    db = g.pop("db", None)
    if db is not None:
        db.close()


def init_db(app=None) -> None:
    """Create tables if they do not exist. Safe to run many times."""
    if app is not None:
        conn = sqlite3.connect(app.config["DATABASE"])
    else:
        conn = get_db()
    conn.executescript(SCHEMA)
    # Phase 1 -> Phase 2 upgrade: add the new columns to an existing database.
    existing = {row[1] for row in conn.execute("PRAGMA table_info(scans)")}
    for column, ddl in (("confidence", "REAL"), ("model_prediction", "TEXT"), ("model_id", "TEXT")):
        if column not in existing:
            conn.execute(f"ALTER TABLE scans ADD COLUMN {column} {ddl}")
    conn.commit()
    if app is not None:
        conn.close()


def save_scan(scan_type, input_text, verdict, summary, details, is_demo=True,
              confidence=None, model_prediction=None, model_id=None) -> int:
    db = get_db()
    cur = db.execute(
        "INSERT INTO scans (scan_type, input_text, verdict, summary, details_json, is_demo, created_at,"
        " confidence, model_prediction, model_id) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
        (
            scan_type,
            input_text[:300],
            verdict,
            summary,
            json.dumps(details, ensure_ascii=False),
            1 if is_demo else 0,
            datetime.now(timezone.utc).isoformat(timespec="seconds"),
            confidence,
            model_prediction,
            model_id,
        ),
    )
    db.commit()
    return cur.lastrowid


def get_stats() -> dict:
    db = get_db()
    row = db.execute(
        "SELECT COUNT(*) AS total,"
        " COALESCE(SUM(verdict='safe'),0) AS safe,"
        " COALESCE(SUM(verdict='suspicious'),0) AS suspicious,"
        " COALESCE(SUM(verdict='scam'),0) AS scam,"
        " COALESCE(SUM(verdict='not_analyzed'),0) AS not_analyzed"
        " FROM scans"
    ).fetchone()
    by_type = {t: 0 for t in SCAN_TYPES}
    for r in db.execute("SELECT scan_type, COUNT(*) AS c FROM scans GROUP BY scan_type"):
        by_type[r["scan_type"]] = r["c"]

    today = datetime.now(timezone.utc).date()
    days = [(today - timedelta(days=i)) for i in range(6, -1, -1)]
    counts = {d.isoformat(): 0 for d in days}
    since = days[0].isoformat()
    for r in db.execute(
        "SELECT substr(created_at,1,10) AS d, COUNT(*) AS c FROM scans WHERE substr(created_at,1,10) >= ? GROUP BY d",
        (since,),
    ):
        if r["d"] in counts:
            counts[r["d"]] = r["c"]
    return {
        "total": row["total"],
        "safe": row["safe"],
        "suspicious": row["suspicious"],
        "scam": row["scam"],
        "not_analyzed": row["not_analyzed"],
        "by_type": by_type,
        "last_7_days": [{"date": d, "count": c} for d, c in counts.items()],
    }


def get_recent(limit: int):
    """Latest scans for the dashboard. Only the small columns the list needs are read."""
    return get_db().execute(
        "SELECT id, scan_type, input_text, verdict, created_at FROM scans ORDER BY id DESC LIMIT ?", (limit,)
    ).fetchall()


def _like_pattern(term: str) -> str:
    """Escape LIKE wildcards so a search for "%" or "_" matches those characters literally."""
    escaped = term.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")
    return f"%{escaped}%"


def get_history(page: int, page_size: int, scan_type=None, verdict=None, search=None):
    """Return (rows, total, page, pages). All filters are optional and combined with AND."""
    where, params = [], []
    if scan_type in SCAN_TYPES:
        where.append("scan_type = ?")
        params.append(scan_type)
    if verdict in VERDICTS:
        where.append("verdict = ?")
        params.append(verdict)
    term = (search or "").strip()[:100]
    if term:
        pattern = _like_pattern(term)
        where.append(
            "(input_text LIKE ? ESCAPE '\\' OR summary LIKE ? ESCAPE '\\'"
            " OR model_prediction LIKE ? ESCAPE '\\' OR model_id LIKE ? ESCAPE '\\'"
            " OR scan_type LIKE ? ESCAPE '\\' OR verdict LIKE ? ESCAPE '\\'"
            " OR CAST(id AS TEXT) LIKE ? ESCAPE '\\')"
        )
        params.extend([pattern] * 7)
    clause = ("WHERE " + " AND ".join(where)) if where else ""
    db = get_db()
    total = db.execute(f"SELECT COUNT(*) FROM scans {clause}", params).fetchone()[0]
    pages = max(1, -(-total // page_size))
    page = min(max(1, page), pages)
    rows = db.execute(
        f"SELECT * FROM scans {clause} ORDER BY id DESC LIMIT ? OFFSET ?",
        params + [page_size, (page - 1) * page_size],
    ).fetchall()
    return rows, total, page, pages


def get_scan(scan_id):
    """Return one scan row by id, or None when it does not exist."""
    if not isinstance(scan_id, int) or scan_id <= 0:
        return None
    return get_db().execute("SELECT * FROM scans WHERE id = ?", (scan_id,)).fetchone()


def delete_scan(scan_id) -> bool:
    """Delete one scan record. Returns True when a row was removed."""
    if not isinstance(scan_id, int) or scan_id <= 0:
        return False
    db = get_db()
    cur = db.execute("DELETE FROM scans WHERE id = ?", (scan_id,))
    db.commit()
    return cur.rowcount > 0


def clear_history() -> None:
    db = get_db()
    db.execute("DELETE FROM scans")
    db.commit()
