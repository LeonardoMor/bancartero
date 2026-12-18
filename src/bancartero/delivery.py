"""Deliver queued events to a private directory or signed webhook."""

import fcntl
import json
import os
import re
import sqlite3
import stat
import sys
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path
from tempfile import NamedTemporaryFile
from time import sleep
from typing import TYPE_CHECKING, Never

if TYPE_CHECKING:
    from .webhook import Webhook

from .store import PUBLISHED, ContinuityError, Store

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


def check_directory(database: Path, directory: Path) -> None:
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


@contextmanager
def _publisher(database: Path) -> Iterator[None]:
    lock = os.open(database.parent, os.O_DIRECTORY | os.O_NOFOLLOW)
    try:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        yield
    finally:
        os.close(lock)


def deliver(
    database: Path,
    directory: Path | Webhook,
    *,
    status: bool = False,
    keep_payloads: bool = False,
) -> dict[str, int]:
    if status:
        return _batch(database, directory, status=True)
    with _publisher(database):
        return _batch(database, directory, keep_payloads=keep_payloads)


def _batch(
    database: Path,
    directory: Path | Webhook,
    *,
    status: bool = False,
    keep_payloads: bool = False,
) -> dict[str, int]:
    if isinstance(directory, Path):
        check_directory(database, directory)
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
            db.execute(PUBLISHED)
            db.execute(
                "CREATE TABLE IF NOT EXISTS retry (event_id TEXT PRIMARY KEY, delay INTEGER NOT NULL) STRICT"
            )
            db.execute("PRAGMA secure_delete = ON")
            rows = db.execute(
                "SELECT events.event_id, payload "
                + _PENDING
                + " ORDER BY events.rowid LIMIT 100"
            ).fetchall()
        filtered = 0
        for key, payload in rows:
            if not re.fullmatch(r"[0-9a-f]{64}", key) or json.loads(payload)["event_id"] != key:
                raise ValueError("event ID mismatch")
            data = payload.encode() + b"\n"
            try:
                if isinstance(directory, Path):
                    publish(directory, key, data)
                elif not directory.send(key, data):
                    filtered += 1
            except OSError as error:
                with db:
                    (delay,) = db.execute(
                        "INSERT INTO retry VALUES (?,5) ON CONFLICT(event_id) DO UPDATE "
                        "SET delay=min(delay*2,300) RETURNING delay",
                        (key,),
                    ).fetchone()
                raise Retry(delay) from error
            with db:
                db.execute("DELETE FROM retry WHERE event_id=?", (key,))
                db.execute("INSERT INTO published VALUES (?) ON CONFLICT DO NOTHING", (key,))
                if not keep_payloads:
                    db.execute("DELETE FROM events WHERE event_id=?", (key,))
        pending = db.execute("SELECT count(*) " + _PENDING).fetchone()[0]
        counts = {"published": len(rows) - filtered, "pending": pending}
        if filtered:
            counts["filtered"] = filtered
        return counts


class Retry(OSError):
    """Last backoff for a pending queue item, including across restarts."""


def follow(database: Path, target: Path | Webhook, *, keep_payloads: bool = False) -> Never:
    with _publisher(database):
        delay = 5
        while True:
            try:
                counts = _batch(database, target, keep_payloads=keep_payloads)
            except (OSError, sqlite3.OperationalError) as error:
                if isinstance(error, Retry):
                    delay = error.args[0]
                print(f"bancartero: delivery unavailable; retry in {delay}s", file=sys.stderr)
                sleep(delay)
                delay = min(delay * 2, 300)
                continue
            delay = 5
            if counts["published"] or counts.get("filtered"):
                print(json.dumps(counts), flush=True)
            if not counts["pending"]:
                sleep(delay)
