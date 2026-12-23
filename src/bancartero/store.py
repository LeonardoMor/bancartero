"""One mailbox checkpoint and its normalized events per private SQLite database."""

import json
import os
import sqlite3
import stat
from hashlib import sha256
from pathlib import Path
from typing import Self

from .events import Event

PUBLISHED = "CREATE TABLE IF NOT EXISTS published (event_id TEXT PRIMARY KEY) STRICT"


class ContinuityError(Exception):
    """Mailbox or UID continuity cannot be established."""


def is_contention(error: sqlite3.OperationalError) -> bool:
    # Extended SQLite result codes keep the primary code in the low byte.
    code = getattr(error, "sqlite_errorcode", 0) & 0xFF
    return code in (sqlite3.SQLITE_BUSY, sqlite3.SQLITE_LOCKED)


class Store:
    def __init__(self, path: Path, *, existing: bool = False) -> None:
        self.existing = existing
        self.path = path.absolute()

    def __enter__(self) -> Self:
        if any(parent.is_symlink() for parent in self.path.parents):
            raise PermissionError("symlink in state directory path")
        if not self.existing:
            self.path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
        directory = self.path.parent.lstat()
        if directory.st_uid != os.geteuid() or directory.st_mode != stat.S_IFDIR | 0o700:
            raise PermissionError("expected private state directory (0700)")
        self._new = False
        for suffix in ("", "-journal", "-wal", "-shm"):
            try:
                info = self.path.with_name(self.path.name + suffix).lstat()
            except FileNotFoundError:
                if not suffix:
                    if self.existing:
                        raise
                    self._new = True
                continue
            if (
                info.st_uid != os.geteuid()
                or info.st_mode != stat.S_IFREG | 0o600
                or info.st_nlink != 1
            ):
                raise PermissionError("expected private state file (0600)")
            if self._new:
                raise ContinuityError("SQLite sidecar without database")
        if self._new:
            self.path.touch(mode=0o600, exist_ok=False)
        self._mailbox: tuple[str, int] | None = None
        self.db = sqlite3.connect(self.path, autocommit=False)
        return self

    def __exit__(self, *args: object) -> None:
        self.db.close()

    def checkpoint(self, source: str) -> tuple[int, int]:
        tables = self.db.execute(
            "SELECT name FROM sqlite_schema WHERE type = 'table' "
            "AND name IN ('events', 'checkpoint')"
        ).fetchall()
        if len(tables) != 2:
            raise ContinuityError("missing state tables")
        try:
            self.db.execute("SELECT rowid, event_id, payload FROM events LIMIT 0")
            rows = self.db.execute(
                "SELECT id, source, validity, uid FROM checkpoint LIMIT 2"
            ).fetchall()
        except sqlite3.OperationalError as exc:
            if is_contention(exc):
                raise
            raise ContinuityError("incomplete state tables") from exc
        if len(rows) != 1:
            raise ContinuityError("missing or ambiguous checkpoint")
        key, saved, validity, uid = rows[0]
        if (
            type(key) is not int
            or key != 1
            or saved != source
            or type(validity) is not int
            or not 1 <= validity <= 4294967295
            or type(uid) is not int
            or not 0 <= uid <= 4294967295
        ):
            raise ContinuityError("invalid checkpoint")
        return validity, uid

    def prepare_delivery(self) -> None:
        self.db.execute(PUBLISHED)
        self.db.execute(
            "CREATE TABLE IF NOT EXISTS retry (event_id TEXT PRIMARY KEY, delay INTEGER NOT NULL) STRICT"
        )
        # Both inserts are positional; IF NOT EXISTS does not validate existing tables.
        key = ("event_id", "TEXT", 1)
        for table, expected in (
            ("published", [key]),
            ("retry", [key, ("delay", "INTEGER", 0)]),
        ):
            columns = self.db.execute(
                "SELECT name, type, pk FROM pragma_table_info(?) ORDER BY cid", (table,)
            ).fetchall()
            if columns != expected:
                raise ContinuityError("invalid delivery tables")

    def start(self, source: str, validity: int, initial_uid: int) -> int:
        self._mailbox = None
        with self.db:
            if self._new:
                self.db.execute("""CREATE TABLE events (
                    event_id TEXT PRIMARY KEY, payload TEXT NOT NULL) STRICT""")
                self.db.execute("""CREATE TABLE checkpoint (
                    id INTEGER PRIMARY KEY CHECK(id = 1), source TEXT NOT NULL,
                    validity INTEGER NOT NULL, uid INTEGER NOT NULL) STRICT""")
                self.db.execute(
                    "INSERT INTO checkpoint VALUES (1, ?, ?, ?)",
                    (source, validity, initial_uid),
                )
            epoch, uid = self.checkpoint(source)
            if epoch != validity:
                raise ContinuityError("mailbox or UIDVALIDITY changed")
            self.db.execute(PUBLISHED)
        self._new = False
        self._mailbox = (source, validity)
        return uid

    def commit(self, previous: int, uid: int, message_key: str, rows: list[Event]) -> None:
        if self._mailbox is None or uid <= previous:
            raise ContinuityError("missing or non-advancing checkpoint")
        with self.db:
            updated = self.db.execute(
                "UPDATE checkpoint SET uid = ? WHERE source = ? AND validity = ? AND uid = ?",
                (uid, *self._mailbox, previous),
            )
            if updated.rowcount != 1:
                raise ContinuityError("stale checkpoint")
            for index, row in enumerate(rows):
                event_id = sha256(f"{message_key}\0{index}".encode()).hexdigest()
                self.db.execute(
                    "INSERT INTO events SELECT ?, ? WHERE NOT EXISTS "
                    "(SELECT 1 FROM published WHERE event_id=?) "
                    "ON CONFLICT(event_id) DO NOTHING",
                    (event_id, json.dumps(row | {"event_id": event_id}), event_id),
                )
