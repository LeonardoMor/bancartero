"""Read-only Gmail watcher. No deliveries, mail payload logs or financial writes."""

import imaplib
import json
import re
import sys
from collections import Counter
from collections.abc import Callable
from hashlib import sha256
from time import sleep
from typing import Protocol

from .banks import discover
from .config import Settings
from .events import Event
from .imap import _HEADER_LIMIT, connect, retryable
from .mail import MAX_BYTES
from .parser import parse
from .store import ContinuityError, Store
from .trust import assess

# Gmail can strip trailing whitespace before a fold in BODY[HEADER] only.
_FOLD = re.compile(rb"(?<![ \t])[ \t]*\r\n[ \t]+")


class Mailbox(Protocol):
    @property
    def validity(self) -> int: ...
    def next_uid(self) -> int: ...
    def uids(self, first: int, last: int, /) -> list[int]: ...
    def headers(self, uid: int, /) -> tuple[bytes, int, int]: ...
    def body(self, uid: int, size: int, /) -> bytes: ...
    def wait(self, seconds: int, /) -> None: ...


def hold(bank: str, reason: str) -> list[Event]:
    template = next((b.review_id for b in discover() if b.name == bank), "mail.review.v1")
    return [
        {
            "schema_version": 1,
            "trust": "unverified",
            "bank": bank or "Unknown",
            "template": template,
            "status": "needs_review",
            "reason": reason,
        }
    ]


def _notice_rewrite(bank: str, full: bytes, peek: bytes) -> str | None:
    # Gmail replaces invalid UTF-8 only in the preview. Match one entire registered field.
    for candidate in discover():
        if candidate.name != bank:
            continue
        for template in candidate.templates:
            subject = template.latin1_subject
            if subject is None or template.shape != "notice" or not template.can_ignore:
                continue
            field = b"\r\nSubject: " + subject + b"\r\n"
            if full.replace(field, field.decode("utf-8", "replace").encode(), 1) == peek:
                return template.id
    return None


def read(session: Mailbox, uid: int) -> tuple[str, list[Event]]:
    header, size, gmid = session.headers(uid)
    key = sha256(f"gmail:{gmid}".encode()).hexdigest()
    if not header:
        return key, hold("", "header_too_large")
    bank, reason = assess(header)
    if reason:
        return key, hold(bank, reason)
    if not bank:
        return key, []
    if size > MAX_BYTES:
        return key, hold(bank, "message_too_large")
    raw = session.body(uid, size)
    if len(raw) != size:
        raise imaplib.IMAP4.abort("inconsistent fetch")
    end = raw.find(b"\r\n\r\n", 0, _HEADER_LIMIT)
    if end < 0:
        return key, hold(bank, "invalid_message")
    full = raw[: end + 4]
    if assess(full) != (bank, ""):
        return key, hold(bank, "invalid_message")
    full, peek = _FOLD.sub(b" ", full), _FOLD.sub(b" ", header)
    notice = None
    if full != peek:
        notice = _notice_rewrite(bank, full, peek)
        if notice is None:
            return key, hold(bank, "invalid_message")
    try:
        rows = parse(raw)
    except ValueError, OverflowError, RecursionError:
        return key, hold(bank, "invalid_message")
    if notice and (
        len(rows) != 1 or rows[0]["template"] != notice or rows[0]["status"] != "ignored"
    ):
        return key, hold(bank, "invalid_message")
    if not rows or any(row["bank"] != bank for row in rows):
        return key, hold(bank, "sender_mismatch")
    for row in rows:
        row["trust"] = "verified"
    return key, rows


def scan(session: Mailbox, store: Store | None, previous: int, upper: int) -> Counter[str]:
    if upper < previous:
        raise ContinuityError("UIDNEXT regressed")
    counts: Counter[str] = Counter()
    while previous < upper:
        last = min(previous + 500, upper)
        uids = session.uids(previous + 1, last)
        if uids != sorted(set(uids)) or any(not previous < uid <= last for uid in uids):
            raise imaplib.IMAP4.abort("invalid search range")
        for uid in uids:
            key, rows = read(session, uid)
            if store is not None:
                store.commit(previous, uid, key, rows)
            previous = uid
            counts.update(str(row["status"]) for row in rows)
        if store is not None and previous < last:
            store.commit(previous, last, "0" * 64, [])
        previous = last
    return counts


def run(
    settings: Settings,
    *,
    once: bool = False,
    history: tuple[int, int] | None = None,
    ready: Callable[[], None] | None = None,
    cancelled: Callable[[], bool] | None = None,
    on_fatal: Callable[[], None] | None = None,
) -> None:
    if history is not None and not (
        1 <= history[0] <= history[1] <= 4294967295 and history[1] - history[0] < 500
    ):
        raise ValueError("invalid history range")
    delay = 1
    while True:
        password = settings.password()
        try:
            with connect(settings.username, password, settings.mailbox, on_fatal) as session:
                upper = session.next_uid() - 1
                if history is not None:
                    if history[1] > upper:
                        raise ValueError("history extends beyond mailbox")
                    print(
                        json.dumps(
                            scan(session, None, history[0] - 1, history[1]), sort_keys=True
                        )
                    )
                    return
                with Store(settings.database) as store:
                    previous = store.start(settings.source, session.validity, upper)
                    if ready is not None:
                        ready()
                        ready = None
                    while True:
                        counts = scan(session, store, previous, upper)
                        if once or counts:
                            print(json.dumps(counts, sort_keys=True), flush=True)
                        if once:
                            return
                        previous = upper
                        session.wait(settings.interval)
                        delay = 1
                        upper = session.next_uid() - 1
        except Exception as error:
            if not retryable(error):
                raise
            # IDLE's DONE can fail while unwinding a shutdown interrupt.
            if cancelled is not None and cancelled():
                raise KeyboardInterrupt from None
            if once or history is not None:
                raise
            print("bancartero: connection interrupted; retrying", file=sys.stderr)
            sleep(delay)
            delay = min(delay * 2, 300)
