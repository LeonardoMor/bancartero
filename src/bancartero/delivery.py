"""Publish a bounded batch to a private, persistent local directory."""

import json
import os
import re
import stat
from pathlib import Path
from tempfile import NamedTemporaryFile

from .store import ContinuityError, Store

_PENDING = "FROM events LEFT JOIN published USING(event_id) WHERE published.event_id IS NULL"


def publish(directory: Path, event_id: str, data: bytes) -> None:
    if not re.fullmatch(r"[0-9a-f]{64}", event_id):
        raise ValueError("invalid event ID")
    target = directory / (event_id + ".json")
    with NamedTemporaryFile(dir=directory, prefix=".bancartero-") as staged:
        staged.write(data)
        staged.flush()
        os.fsync(staged.fileno())
        try:
            os.link(staged.name, target)
        except FileExistsError:
            # A crash after publication can leave a complete, unrecorded file.
            fd = os.open(target, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
            with os.fdopen(fd, "rb") as existing:
                info = os.fstat(fd)
                if info.st_uid != os.geteuid() or info.st_mode != stat.S_IFREG | 0o600:
                    raise PermissionError("unsafe destination") from None
                if existing.read(len(data) + 1) != data:
                    raise ValueError("conflicting destination") from None
                os.fsync(fd)
    parent = os.open(directory, os.O_DIRECTORY | os.O_RDONLY)
    try:
        os.fsync(parent)
    finally:
        os.close(parent)


def deliver(database: Path, directory: Path, *, status: bool = False) -> dict[str, int]:
    directory = directory.absolute()
    if any(p.is_symlink() for p in directory.parents):
        raise PermissionError("unsafe output path")
    info = directory.lstat()
    if info.st_uid != os.geteuid() or info.st_mode != stat.S_IFDIR | 0o700:
        raise PermissionError("expected private output directory")
    state = database.parent.resolve()
    out = directory.resolve()
    if out.is_relative_to(state) or state.is_relative_to(out) or out.samefile(state):
        raise ValueError("separate state and output directories required")
    with Store(database, existing=True) as store:
        db = store.db
        with db:
            if not db.execute("SELECT 1 FROM checkpoint WHERE id=1").fetchone():
                raise ContinuityError("missing checkpoint")
            if status:
                ledger = db.execute(
                    "SELECT 1 FROM sqlite_schema WHERE type='table' AND name='published'"
                ).fetchone()
                source = _PENDING if ledger else "FROM events"
                return {"pending": db.execute("SELECT count(*) " + source).fetchone()[0]}
            db.execute(
                "CREATE TABLE IF NOT EXISTS published (event_id TEXT PRIMARY KEY) STRICT"
            )
            rows = db.execute(
                "SELECT events.event_id, payload "
                + _PENDING
                + " ORDER BY events.rowid LIMIT 100"
            ).fetchall()
        for key, payload in rows:
            if json.loads(payload)["event_id"] != key:
                raise ValueError("event ID mismatch")
            publish(directory, key, payload.encode() + b"\n")
            with db:
                db.execute("INSERT INTO published VALUES (?) ON CONFLICT DO NOTHING", (key,))
        pending = db.execute("SELECT count(*) " + _PENDING).fetchone()[0]
        return {"published": len(rows), "pending": pending}
