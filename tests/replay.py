"""Standalone development replay. Never shipped or imported by Bancartero."""

import argparse
import imaplib
import json
import re
import secrets
import socket
import sqlite3
import ssl
import subprocess
import sys
import time
from collections import Counter
from collections.abc import Callable, Iterator
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing, contextmanager, redirect_stdout, suppress
from dataclasses import dataclass, field, replace
from email.parser import BytesHeaderParser
from email.utils import getaddresses
from hashlib import sha256
from io import StringIO
from pathlib import Path
from tempfile import TemporaryDirectory
from typing import Self
from unittest.mock import patch

from jsonschema import Draft202012Validator

from bancartero import watch
from bancartero.banks import routes
from bancartero.config import Settings, load
from bancartero.imap import Session, logout
from bancartero.imap import connect as gmail_connect
from bancartero.mail import MAX_BYTES
from bancartero.schema import schema
from bancartero.store import Store
from bancartero.trust import assess


@dataclass(frozen=True)
class Notice:
    header: bytes = field(repr=False)
    body: bytes | None = field(repr=False)
    identity: int
    size: int = 0


def example() -> Notice:
    raw = (
        b"Received: from mail.example.invalid by mx.google.com with ESMTPS id example; "
        b"Tue, 15 Dec 2026 10:00:00 -0800 (PST)\r\n"
        b"Authentication-Results: mx.google.com; dkim=pass header.i=@baccredomatic.cr; "
        b"dmarc=pass header.from=baccredomatic.cr\r\n"
        + Path("tests/fixtures/bac/purchase.mime").read_bytes().replace(b"\n", b"\r\n")
    )
    return Notice(raw.partition(b"\r\n\r\n")[0] + b"\r\n\r\n", raw, 1)


def contexts(tmp: str) -> tuple[ssl.SSLContext, ssl.SSLContext]:
    key = Path(tmp) / "key.pem"
    cert = Path(tmp) / "cert.pem"
    subprocess.run(
        [
            "openssl",
            "req",
            "-x509",
            "-newkey",
            "rsa:2048",
            "-nodes",
            "-days",
            "1",
            "-subj",
            "/CN=imap.gmail.com",
            "-addext",
            "subjectAltName=DNS:imap.gmail.com,IP:127.0.0.1",
            "-keyout",
            str(key),
            "-out",
            str(cert),
        ],
        capture_output=True,
        check=True,
        timeout=15,
    )
    server = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
    server.load_cert_chain(cert, key)
    client = ssl.create_default_context(cafile=str(cert))
    return server, client


@dataclass
class Mailbox:
    messages: list[Notice]
    interval: float
    burst: int
    disconnect: int | None
    password: str = field(default_factory=lambda: secrets.token_hex(32), repr=False)
    visible: int = 0
    notifications: int = 0
    bodies: int = 0
    connections: int = 0

    def fetch(self, uid: int, part: bytes, count: int) -> bytes:
        if not 1 <= uid <= self.visible:
            raise ValueError
        notice = self.messages[uid - 1]
        info = f"* {uid} FETCH (UID {uid}"
        if part:
            size = len(notice.body) if notice.body is not None else notice.size
            info += f" X-GM-MSGID {notice.identity} RFC822.SIZE {size}"
            data = notice.header[:count]
        else:
            if notice.body is None:
                raise ValueError("unexpected body fetch")
            self.bodies += 1
            data = notice.body[:count]
        return (
            info.encode()
            + b" BODY["
            + part
            + b"]<0> {"
            + str(len(data)).encode()
            + b"}\r\n"
            + data
            + b")\r\n"
        )

    def serve(self, listener: socket.socket, context: ssl.SSLContext) -> None:
        sock, _ = listener.accept()
        sock.settimeout(10)
        with context.wrap_socket(sock, server_side=True) as tls, tls.makefile("rb") as stream:
            tls.setsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY, 1)
            tls.sendall(b"* OK replay\r\n")
            authenticated = False
            while line := stream.readline(4096):
                tag, command = line.removesuffix(b"\r\n").split(b" ", 1)
                reply = b""
                if command == b"CAPABILITY":
                    reply = b"* CAPABILITY IMAP4rev1 X-GM-EXT-1 IDLE\r\n"
                elif secrets.compare_digest(
                    command, f'LOGIN replay "{self.password}"'.encode()
                ):
                    authenticated = True
                elif not authenticated:
                    raise ValueError("invalid loopback client")
                elif command == b"EXAMINE INBOX":
                    reply = (
                        f"* {self.visible} EXISTS\r\n* OK [UIDVALIDITY 99] stable\r\n"
                        f"* OK [UIDNEXT {self.visible + 1}] next\r\n"
                    ).encode()
                elif search := re.fullmatch(rb"UID SEARCH UID (\d+):(\d+)", command):
                    uids = range(int(search[1]), min(self.visible, int(search[2])) + 1)
                    reply = b"* SEARCH " + " ".join(map(str, uids)).encode() + b"\r\n"
                elif fetch := re.fullmatch(
                    rb"UID FETCH (\d+) \(UID (?:RFC822.SIZE X-GM-MSGID )?BODY\.PEEK\[(HEADER)?\]<0\.(\d+)>\)",
                    command,
                ):
                    uid = int(fetch[1])
                    if uid == self.disconnect:
                        self.disconnect = None
                        return
                    reply = self.fetch(uid, fetch[2] or b"", int(fetch[3]))
                elif command == b"IDLE" and self.visible < len(self.messages):
                    tls.sendall(b"+ idling\r\n")
                    time.sleep(self.interval)
                    self.visible = min(len(self.messages), self.visible + self.burst)
                    self.notifications += 1
                    tls.sendall(f"* {self.visible} EXISTS\r\n".encode())
                    if stream.readline(64) != b"DONE\r\n":
                        raise ValueError("missing DONE")
                elif command == b"LOGOUT":
                    tls.sendall(b"* BYE replay complete\r\n" + tag + b" OK done\r\n")
                    return
                else:
                    raise ValueError("unexpected IMAP command")
                tls.sendall(reply + tag + b" OK done\r\n")


class Finished(Exception):
    pass


def replay(
    messages: list[Notice],
    *,
    interval: float = 0,
    burst: int = 1,
    disconnect: int | None = None,
) -> dict[str, object]:
    if not 1 <= len(messages) <= 500 or not 0 <= interval <= 5 or not 1 <= burst <= 500:
        raise ValueError("invalid replay bounds")
    if disconnect is not None and not 1 <= disconnect <= len(messages):
        raise ValueError("invalid disconnect point")
    box = Mailbox(messages, interval, burst, disconnect)
    uri = f"file:{secrets.token_hex(16)}?mode=memory&cache=shared"

    class MemoryStore(Store):
        def __enter__(self) -> Self:
            self.db = sqlite3.connect(uri, uri=True, autocommit=False)
            self._new = not self.db.execute("SELECT 1 FROM sqlite_schema").fetchone()
            return self

    class LocalSession(Session):
        def wait(self, seconds: int) -> None:
            if box.visible == len(messages):
                raise Finished
            super().wait(seconds)

    with TemporaryDirectory() as tmp, closing(sqlite3.connect(uri, uri=True)) as db:
        server, client = contexts(tmp)

        @contextmanager
        def connect(
            user: str, password: str, mailbox: str, on_fatal: Callable[[], None] | None = None
        ) -> Iterator[Session]:
            box.connections += 1
            if box.connections > 3:
                raise ValueError("replay retry limit")
            with socket.socket() as listener, ThreadPoolExecutor(1) as pool:
                listener.bind(("127.0.0.1", 0))
                listener.listen(1)
                listener.settimeout(10)
                future = pool.submit(box.serve, listener, server)
                imap = imaplib.IMAP4_SSL(
                    "127.0.0.1", listener.getsockname()[1], ssl_context=client, timeout=10
                )
                try:
                    imap.login(user, password)
                    yield LocalSession(imap, mailbox)
                finally:
                    logout(imap)
                    future.result(timeout=12)

        settings = Settings(
            "replay", Path(tmp) / "unused", Path(tmp) / "unused-state", "INBOX", 10
        )
        with (
            patch.object(watch, "connect", connect),
            patch.object(watch, "Store", MemoryStore),
            patch.object(Settings, "password", return_value=box.password),
            redirect_stdout(StringIO()),
        ):
            with suppress(Finished):
                watch.run(settings)
            if db.execute("SELECT uid FROM checkpoint").fetchone() != (len(messages),):
                raise ValueError("incomplete checkpoint")
            before = db.execute("PRAGMA data_version").fetchone()
            fetched = box.bodies
            watch.run(settings, once=True)
            if db.execute("PRAGMA data_version").fetchone() != before or box.bodies != fetched:
                raise ValueError("restart replayed events")
        validator = Draft202012Validator(schema(watch=True))
        # Every selected bank message must produce at least row zero, even on review.
        expected = set()
        for message in messages:
            key = sha256(f"gmail:{message.identity}".encode()).hexdigest()
            expected.add(sha256(key.encode() + b"\0" + b"0").hexdigest())
        unique = len(expected)
        statuses: Counter[str] = Counter()
        reasons: Counter[str] = Counter()
        templates: Counter[str] = Counter()
        for (payload,) in db.execute("SELECT payload FROM events"):
            row = json.loads(payload)
            if not validator.is_valid(row):
                raise ValueError("invalid watcher event")
            expected.discard(row["event_id"])
            statuses[row["status"]] += 1
            templates[row["template"]] += 1
            if "reason" in row:
                reasons[row["reason"]] += 1
        if expected:
            raise ValueError("missing event")
        return {
            "unique_messages": unique,
            "messages": len(messages),
            "events": statuses.total(),
            "statuses": dict(statuses),
            "reasons": dict(reasons),
            "templates": dict(templates),
            "notifications": box.notifications,
            "bodies": box.bodies,
            "reconnections": box.connections - 2,
            "restarted": True,
        }


def _flags(session: Session, uids: list[int]) -> dict[int, set[bytes]]:
    status, rows = session._client.uid("FETCH", ",".join(map(str, uids)), "(FLAGS)")
    flags: dict[int, set[bytes]] = {}
    for row in rows:
        if not isinstance(row, bytes):
            raise TypeError("missing flags")
        uid = re.search(rb"\bUID ([0-9]+)\b", row)
        values = re.search(rb"\bFLAGS \(([^()]*)\)", row)
        if not uid or not values or int(uid[1]) in flags:
            raise ValueError("invalid flags")
        flags[int(uid[1])] = set(values[1].lower().split())
    if status != "OK" or sorted(flags) != uids:
        raise ValueError("missing flags")
    return flags


def selection(senders: list[str], limit: int) -> None:
    addresses, _ = routes()
    if (
        not senders
        or not 1 <= limit <= 100
        or len(senders) * limit > 500
        or any(
            s not in addresses or not re.fullmatch(r"[a-z0-9_.+-]+@[a-z0-9.-]+", s)
            for s in senders
        )
    ):
        raise ValueError("registered senders and bounded selection required")


def capture(session: Session, senders: list[str], limit: int) -> list[Notice]:
    """Only exact registered From matches get past the header filter."""
    selection(senders, limit)
    found: dict[int, str] = {}
    for sender in dict.fromkeys(senders):
        status, rows = session._client.uid("SEARCH", "FROM", f'"{sender}"')
        if status != "OK" or len(rows) != 1 or not isinstance(rows[0], bytes):
            raise ValueError("invalid search")
        ids = [int(i) for i in rows[0].split()]
        if any(not 1 <= i < 2**32 for i in ids):
            raise ValueError("invalid uid")
        for uid in sorted(ids)[-limit:]:
            if found.setdefault(uid, sender) != sender:
                raise ValueError("ambiguous sender search hit")
    uids = sorted(found)
    if not uids:
        return []
    before = _flags(session, uids)
    items = []
    total = 0
    try:
        for uid in uids:
            header, size, identity = session.headers(uid)
            addresses = getaddresses(BytesHeaderParser().parsebytes(header).get_all("From", []))
            if len(addresses) != 1 or addresses[0][1].lower() != found[uid]:
                raise ValueError("sender search mismatch")
            bank, reason = assess(header)
            if not bank:
                continue
            fetch = not reason and size <= MAX_BYTES
            total += len(header) + (size if fetch else 0)
            if total > 64 * 1024 * 1024:
                raise ValueError("capture limit")
            body = session.body(uid, size) if fetch else None
            items.append(Notice(header, body, identity, size))
    finally:
        if before != _flags(session, uids):
            raise ValueError("flags changed")
    return items


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--gmail-config", type=Path)
    parser.add_argument("--sender", action="append", default=[])
    parser.add_argument("--per-sender", type=int, default=5)
    parser.add_argument("--count", type=int, help="synthetic only")
    parser.add_argument("--mode", choices=("fast", "timed"), default="fast")
    parser.add_argument("--interval", type=float, default=1.0)
    parser.add_argument("--burst", type=int)
    parser.add_argument("--disconnect", type=int)
    parser.add_argument("--duplicate", action="store_true")
    args = parser.parse_args(argv)
    try:
        if not 0 < args.interval <= 5 or (
            args.burst is not None and not 1 <= args.burst <= 500
        ):
            raise ValueError
        if args.gmail_config:
            if args.count is not None:
                raise ValueError
            selection(args.sender, args.per_sender)
            count = len(set(args.sender)) * args.per_sender
        else:
            count = 1 if args.count is None else args.count
            if args.sender or count < 1:
                raise ValueError
        planned = count + args.duplicate
        if planned > 500 or (
            args.disconnect is not None and not 1 <= args.disconnect <= planned
        ):
            raise ValueError
        if args.gmail_config:
            settings = load(args.gmail_config)
            with gmail_connect(
                settings.username, settings.password(), settings.mailbox
            ) as session:
                items = capture(session, args.sender, args.per_sender)
        else:
            sample = example()
            items = [replace(sample, identity=i + 1) for i in range(count)]
        if args.duplicate and items:
            items.append(items[0])
        timed = args.mode == "timed"
        result = replay(
            items,
            interval=args.interval if timed else 0,
            burst=args.burst or (1 if timed else 500),
            disconnect=args.disconnect,
        )
        if args.gmail_config:
            result["flags_unchanged"] = True
        print(json.dumps(result, sort_keys=True))
        return 0
    except Exception:  # noqa: BLE001 - never print provider exceptions or payloads
        print(
            "Replay failed: check selection, configuration, transport or validation.",
            file=sys.stderr,
        )
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
