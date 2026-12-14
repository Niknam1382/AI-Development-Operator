"""SQLite persistence for sessions, cycles, transfers and events.

All writes use explicit transactions.  Message payloads are stored together with
their SHA-256 so a transfer can always be proven.

Version 1.1 adds:
- a versioned, safe schema migration (the database is backed up first);
- auditable human resolution of an uncertain transfer;
- capture metadata (method, message identity) on every transfer row.
"""
from __future__ import annotations

import hashlib
import shutil
import sqlite3
import threading
import uuid
from datetime import datetime
from pathlib import Path
from typing import Any, Optional

from .paths import DB_PATH, ensure_dirs

SCHEMA_VERSION = 2

SCHEMA = """
CREATE TABLE IF NOT EXISTS meta (
    key TEXT PRIMARY KEY,
    value TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS sessions (
    id TEXT PRIMARY KEY,
    started_at TEXT NOT NULL,
    stopped_at TEXT,
    planned_stop TEXT,
    status TEXT NOT NULL,
    cycles_completed INTEGER NOT NULL DEFAULT 0,
    note TEXT
);
CREATE TABLE IF NOT EXISTS cycles (
    id TEXT PRIMARY KEY,
    session_id TEXT NOT NULL,
    number INTEGER NOT NULL,
    started_at TEXT NOT NULL,
    finished_at TEXT,
    status TEXT NOT NULL DEFAULT 'open'
);
CREATE TABLE IF NOT EXISTS transfers (
    id TEXT PRIMARY KEY,
    cycle_id TEXT,
    session_id TEXT,
    direction TEXT NOT NULL,
    source_app TEXT NOT NULL,
    target_app TEXT NOT NULL,
    created_at TEXT NOT NULL,
    content TEXT NOT NULL,
    sha256 TEXT NOT NULL,
    status TEXT NOT NULL,
    verified_at TEXT,
    retries INTEGER NOT NULL DEFAULT 0,
    note TEXT,
    capture_method TEXT,
    message_identity TEXT,
    resolved_by TEXT,
    resolution TEXT
);
CREATE TABLE IF NOT EXISTS events (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    ts TEXT NOT NULL,
    session_id TEXT,
    state TEXT,
    level TEXT NOT NULL,
    message TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS allowance (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    ts TEXT NOT NULL,
    daily_hours TEXT,
    session_remaining TEXT,
    note TEXT
);
CREATE INDEX IF NOT EXISTS idx_transfers_cycle ON transfers(cycle_id);
CREATE INDEX IF NOT EXISTS idx_events_session ON events(session_id);
"""

MIGRATION_COLUMNS = {
    "capture_method": "TEXT",
    "message_identity": "TEXT",
    "resolved_by": "TEXT",
    "resolution": "TEXT",
}

# Transfer status vocabulary.
PREPARED = "prepared"
SENDING = "sending"
SENT_UNCONFIRMED = "sent_unconfirmed"
VERIFIED = "verified"
FAILED_BEFORE_SEND = "failed_before_send"
ABANDONED = "abandoned_after_human_review"
UNRESOLVED_STATUSES = (PREPARED, SENDING, SENT_UNCONFIRMED, "pending")


def sha256_text(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def now_iso() -> str:
    return datetime.now().isoformat(timespec="seconds")


class Storage:
    def __init__(self, db_path: Optional[Path] = None):
        ensure_dirs()
        self.path = Path(db_path) if db_path else DB_PATH
        self._lock = threading.RLock()
        self._closed = False
        self._conn = sqlite3.connect(str(self.path), check_same_thread=False)
        self._conn.row_factory = sqlite3.Row
        self._migrate()
        try:
            import os
            os.chmod(self.path, 0o600)
        except Exception:
            pass

    # ---------- schema ----------
    def _migrate(self) -> None:
        with self._conn:
            self._conn.executescript(SCHEMA)
            columns = {row["name"] for row in self._conn.execute("PRAGMA table_info(transfers)")}
            missing = {k: v for k, v in MIGRATION_COLUMNS.items() if k not in columns}
            if missing:
                self._backup("pre_migration")
                for name, sql_type in missing.items():
                    self._conn.execute(f"ALTER TABLE transfers ADD COLUMN {name} {sql_type}")
            row = self._conn.execute("SELECT value FROM meta WHERE key='schema_version'").fetchone()
            current = int(row["value"]) if row else 1
            if current < SCHEMA_VERSION:
                self._backup(f"v{current}_to_v{SCHEMA_VERSION}")
                self._conn.execute(
                    "INSERT INTO meta(key, value) VALUES('schema_version', ?) "
                    "ON CONFLICT(key) DO UPDATE SET value=excluded.value", (str(SCHEMA_VERSION),))
            elif row is None:
                self._conn.execute("INSERT INTO meta(key, value) VALUES('schema_version', ?)",
                                   (str(SCHEMA_VERSION),))

    def _backup(self, tag: str) -> Optional[Path]:
        try:
            if not self.path.exists() or self.path.stat().st_size == 0:
                return None
            target = self.path.parent / f"operator_state_backup_{tag}_{datetime.now():%Y%m%d_%H%M%S}.db"
            if target.exists():
                return target
            shutil.copy2(self.path, target)
            return target
        except Exception:
            return None

    def schema_version(self) -> int:
        with self._lock:
            row = self._conn.execute("SELECT value FROM meta WHERE key='schema_version'").fetchone()
            return int(row["value"]) if row else 0

    def close(self) -> None:
        with self._lock:
            if self._closed:
                return
            self._closed = True
            try:
                self._conn.close()
            except Exception:
                pass

    @property
    def closed(self) -> bool:
        return self._closed

    # ---------- sessions ----------
    def start_session(self, planned_stop: datetime) -> str:
        sid = uuid.uuid4().hex
        with self._lock, self._conn:
            self._conn.execute(
                "INSERT INTO sessions (id, started_at, planned_stop, status) VALUES (?,?,?,?)",
                (sid, now_iso(), planned_stop.isoformat(timespec="seconds"), "running"),
            )
        return sid

    def end_session(self, session_id: str, status: str, cycles: int = 0) -> None:
        with self._lock, self._conn:
            self._conn.execute(
                "UPDATE sessions SET stopped_at=?, status=?, cycles_completed=? WHERE id=?",
                (now_iso(), status, cycles, session_id),
            )

    def last_session(self) -> Optional[sqlite3.Row]:
        with self._lock:
            cur = self._conn.execute("SELECT * FROM sessions ORDER BY started_at DESC LIMIT 1")
            return cur.fetchone()

    def mark_interrupted(self) -> None:
        with self._lock, self._conn:
            self._conn.execute(
                "UPDATE sessions SET status='interrupted' WHERE status='running'"
            )

    # ---------- cycles ----------
    def open_cycle(self, session_id: str, number: int) -> str:
        cid = uuid.uuid4().hex
        with self._lock, self._conn:
            self._conn.execute(
                "INSERT INTO cycles (id, session_id, number, started_at, status) VALUES (?,?,?,?,'open')",
                (cid, session_id, number, now_iso()),
            )
        return cid

    def close_cycle(self, cycle_id: str, status: str = "done") -> None:
        with self._lock, self._conn:
            self._conn.execute(
                "UPDATE cycles SET finished_at=?, status=? WHERE id=?",
                (now_iso(), status, cycle_id),
            )

    def completed_cycles(self, session_id: str) -> int:
        with self._lock:
            cur = self._conn.execute(
                "SELECT COUNT(*) FROM cycles WHERE session_id=? AND status='done'", (session_id,)
            )
            return int(cur.fetchone()[0])

    # ---------- transfers ----------
    def create_transfer(self, *, cycle_id: str, session_id: str, direction: str,
                        source_app: str, target_app: str, content: str,
                        capture_method: str = "", message_identity: str = "") -> str:
        """Create the durable row.  This must happen before the UI send."""
        tid = uuid.uuid4().hex
        with self._lock, self._conn:
            self._conn.execute(
                "INSERT INTO transfers (id, cycle_id, session_id, direction, source_app, target_app,"
                " created_at, content, sha256, status, capture_method, message_identity)"
                " VALUES (?,?,?,?,?,?,?,?,?,?,?,?)",
                (tid, cycle_id, session_id, direction, source_app, target_app,
                 now_iso(), content, sha256_text(content), PREPARED,
                 capture_method, message_identity),
            )
        return tid

    def set_transfer_status(self, transfer_id: str, status: str, *, retries: int = 0,
                            note: str = "", verified: bool = False) -> None:
        with self._lock, self._conn:
            self._conn.execute(
                "UPDATE transfers SET status=?, retries=?, note=?, verified_at=? WHERE id=?",
                (status, retries, note, now_iso() if verified else None, transfer_id),
            )

    def get_transfer(self, transfer_id: str) -> Optional[sqlite3.Row]:
        with self._lock:
            cur = self._conn.execute("SELECT * FROM transfers WHERE id=?", (transfer_id,))
            return cur.fetchone()

    def last_transfer(self, direction: Optional[str] = None) -> Optional[sqlite3.Row]:
        with self._lock:
            if direction:
                cur = self._conn.execute(
                    "SELECT * FROM transfers WHERE direction=? ORDER BY created_at DESC, rowid DESC LIMIT 1",
                    (direction,),
                )
            else:
                cur = self._conn.execute(
                    "SELECT * FROM transfers ORDER BY created_at DESC, rowid DESC LIMIT 1"
                )
            return cur.fetchone()

    def unconfirmed_transfers(self) -> list[sqlite3.Row]:
        with self._lock:
            cur = self._conn.execute(
                f"SELECT * FROM transfers WHERE status IN ({','.join('?' * len(UNRESOLVED_STATUSES))})"
                " ORDER BY rowid DESC", UNRESOLVED_STATUSES)
            return cur.fetchall()

    # v1.1 recovery API ------------------------------------------------
    def get_unresolved_transfers(self) -> list[sqlite3.Row]:
        return self.unconfirmed_transfers()

    def has_unresolved_transfers(self) -> bool:
        return bool(self.unconfirmed_transfers())

    def get_transfer_details(self, transfer_id: str) -> Optional[dict[str, Any]]:
        row = self.get_transfer(transfer_id)
        if row is None:
            return None
        data = dict(row)
        content = data.get("content") or ""
        data["char_count"] = len(content)
        data["hash_prefix"] = (data.get("sha256") or "")[:16]
        data["payload_preserved"] = bool(content)
        return data

    def resolve_transfer_as_delivered(self, transfer_id: str, *, actor: str,
                                      note: str = "") -> bool:
        """Human confirmed that the destination holds the message."""
        return self._resolve(transfer_id, VERIFIED, actor,
                             note or "confirmed delivered by the operator")

    def resolve_transfer_as_not_delivered(self, transfer_id: str, *, actor: str,
                                          note: str = "") -> bool:
        """Human confirmed the destination does not hold the message."""
        return self._resolve(transfer_id, ABANDONED, actor,
                             note or "confirmed NOT delivered by the operator")

    def _resolve(self, transfer_id: str, status: str, actor: str, note: str) -> bool:
        with self._lock, self._conn:
            row = self._conn.execute(
                "SELECT status FROM transfers WHERE id=?", (transfer_id,)).fetchone()
            if row is None:
                return False
            self._conn.execute(
                "UPDATE transfers SET status=?, resolved_by=?, resolution=?, note=?,"
                " verified_at=? WHERE id=?",
                (status, actor, status, note,
                 now_iso() if status == VERIFIED else None, transfer_id),
            )
            self._conn.execute(
                "INSERT INTO events (ts, session_id, state, level, message)"
                " SELECT ?, session_id, 'HUMAN_INTERVENTION', 'WARNING', ?"
                " FROM transfers WHERE id=?",
                (now_iso(), f"transfer {transfer_id[:8]} resolved as {status} by {actor}: {note}",
                 transfer_id),
            )
        return True

    def recent_transfers(self, limit: int = 20) -> list[sqlite3.Row]:
        with self._lock:
            if self._closed:
                return []
            cur = self._conn.execute(
                "SELECT * FROM transfers ORDER BY rowid DESC LIMIT ?", (limit,))
            return cur.fetchall()

    def transfer_count(self, session_id: str) -> int:
        with self._lock:
            cur = self._conn.execute(
                "SELECT COUNT(*) FROM transfers WHERE session_id=? AND status='verified'",
                (session_id,),
            )
            return int(cur.fetchone()[0])

    # ---------- events ----------
    def log_event(self, *, session_id: Optional[str], state: str, level: str, message: str) -> None:
        with self._lock:
            if self._closed:
                return
            with self._conn:
                self._conn.execute(
                    "INSERT INTO events (ts, session_id, state, level, message) VALUES (?,?,?,?,?)",
                    (now_iso(), session_id, state, level, message),
                )

    def recent_events(self, limit: int = 100) -> list[sqlite3.Row]:
        with self._lock:
            if self._closed:
                return []
            cur = self._conn.execute("SELECT * FROM events ORDER BY id DESC LIMIT ?", (limit,))
            return cur.fetchall()

    # ---------- allowance ----------
    def record_allowance(self, daily_hours: str, session_remaining: str, note: str = "") -> None:
        with self._lock, self._conn:
            self._conn.execute(
                "INSERT INTO allowance (ts, daily_hours, session_remaining, note) VALUES (?,?,?,?)",
                (now_iso(), daily_hours, session_remaining, note),
            )

    def last_allowance(self) -> Optional[sqlite3.Row]:
        with self._lock:
            cur = self._conn.execute("SELECT * FROM allowance ORDER BY id DESC LIMIT 1")
            return cur.fetchone()
