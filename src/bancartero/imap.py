"""Read-only Gmail IMAP transport."""

import imaplib
import re
import ssl
import time
from collections.abc import Callable, Iterator
from contextlib import contextmanager, suppress
from imaplib import IMAP4

from .mail import MAX_BYTES

_HEADER_LIMIT = 64 * 1024
_FLAGS = re.compile(
    rb"[1-9][0-9]* \((?:UID [0-9]+ )?FLAGS \([^()]*\)(?: UID [0-9]+)?\)", re.IGNORECASE
)


def _ok(status: str) -> None:
    if status != "OK":
        raise IMAP4.abort


def _number(value: bytes, limit: int = 2**32 - 1) -> int:
    if not value.isdigit() or len(value) > 20 or value.startswith(b"0") or int(value) > limit:
        raise IMAP4.abort
    return int(value)


def _single(data: object) -> bytes:
    match data:
        case [bytes(value)]:
            return value
    raise IMAP4.abort


class Session:
    def __init__(self, client: IMAP4, mailbox: str) -> None:
        self._client = client
        self._mailbox = mailbox
        self.validity = self._examine()

    def _examine(self) -> int:
        status, counts = self._client.select(self._mailbox, readonly=True)
        if status != "OK":
            raise ValueError("mailbox selection rejected")
        if not counts or any(not isinstance(n, bytes) or not n.isdigit() for n in counts):
            raise IMAP4.abort
        return _number(_single(self._client.response("UIDVALIDITY")[1]))

    def next_uid(self) -> int:
        # EXAMINE flushes cached responses and gets a fresh UIDNEXT even after IDLE.
        if self._examine() != self.validity:
            raise IMAP4.abort
        return _number(_single(self._client.response("UIDNEXT")[1]))

    def uids(self, first: int, last: int) -> list[int]:
        status, data = self._client.uid("SEARCH", "UID", f"{first}:{last}")
        _ok(status)
        line = _single(data)
        result = sorted(_number(token) for token in line.split(b" ")) if line else []
        if len(set(result)) != len(result) or any(not first <= uid <= last for uid in result):
            raise IMAP4.abort
        return result

    def _fetch(self, uid: int, section: str, count: int) -> tuple[bytes, dict[bytes, int]]:
        fields = "UID RFC822.SIZE X-GM-MSGID" if section else "UID"
        request = f"({fields} BODY.PEEK[{section}]<0.{count}>)"
        status, data = self._client.uid("FETCH", str(uid), request)
        _ok(status)
        # imaplib splits a literal from its trailer; UID can follow the literal.
        rows = [
            item for item in data if not isinstance(item, bytes) or not _FLAGS.fullmatch(item)
        ]
        match rows:
            case [(bytes(prefix), bytes(raw)), bytes(trailer)]:
                pass
            case _:
                raise IMAP4.abort
        marker = f"BODY[{section}]<0> {{{len(raw)}}}".encode()
        if not prefix.upper().endswith(marker) or len(raw) > count:
            raise IMAP4.abort
        before = re.fullmatch(rb"[1-9][0-9]* \(((?:[\w.-]+ [0-9]+ )*)", prefix[: -len(marker)])
        after = re.fullmatch(rb"((?: [\w.-]+ [0-9]+)*)\)", trailer)
        if not before or not after:
            raise IMAP4.abort
        parts = (before[1] + after[1]).upper().split()
        names = fields.encode().split()
        if len(parts) != 2 * len(names) or set(parts[::2]) != set(names):
            raise IMAP4.abort
        values = {
            name: _number(value, 2**64 - 1 if name == b"X-GM-MSGID" else 2**32 - 1)
            for name, value in zip(parts[::2], parts[1::2], strict=True)
        }
        if values[b"UID"] != uid:
            raise IMAP4.abort
        return raw, values

    def headers(self, uid: int) -> tuple[bytes, int, int]:
        raw, values = self._fetch(uid, "HEADER", _HEADER_LIMIT + 1)
        size = values[b"RFC822.SIZE"]
        if len(raw) > size:
            raise IMAP4.abort
        if len(raw) > _HEADER_LIMIT:
            raw = b""
        elif not raw.endswith(b"\r\n\r\n") and raw != b"\r\n":
            raise IMAP4.abort
        return raw, size, values[b"X-GM-MSGID"]

    def body(self, uid: int, size: int) -> bytes:
        if not 0 < size <= MAX_BYTES:
            raise IMAP4.abort
        raw, _ = self._fetch(uid, "", size)
        if len(raw) != size:
            raise IMAP4.abort
        return raw

    def wait(self, seconds: int) -> None:
        duration = min(seconds, 29 * 60)
        if "IDLE" in self._client.capabilities:
            with self._client.idle(duration=duration) as notifications:
                event = next(iter(notifications), None)
                if event and event[0] in {"BYE", "NO", "BAD"}:
                    raise IMAP4.abort
        else:
            time.sleep(duration)


def logout(client: IMAP4) -> None:
    # imaplib skips shutdown when LOGOUT fails on an already broken connection.
    try:
        client.logout()
    except IMAP4.error, OSError:
        with suppress(OSError):
            client.shutdown()


def retryable(error: BaseException) -> bool:
    return isinstance(error, (IMAP4.error, OSError, EOFError)) and not isinstance(
        error, (ssl.SSLCertVerificationError, PermissionError)
    )


@contextmanager
def connect(
    username: str, password: str, mailbox: str, on_fatal: Callable[[], None] | None = None
) -> Iterator[Session]:
    try:
        client = imaplib.IMAP4_SSL(
            "imap.gmail.com", 993, ssl_context=ssl.create_default_context(), timeout=30
        )
        try:
            try:
                status, _ = client.login(username, password)
            except IMAP4.abort:
                raise
            except IMAP4.error:
                raise ValueError("login rejected") from None
            if status != "OK":
                raise ValueError("login rejected")
            yield Session(client, mailbox)
        except BaseException as error:
            # LOGOUT can block even after a fatal login or watcher error.
            if on_fatal is not None and not retryable(error):
                on_fatal()
            raise
        finally:
            logout(client)
    except IMAP4.error:
        raise IMAP4.abort from None
