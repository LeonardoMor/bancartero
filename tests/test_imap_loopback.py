"""Real imaplib and TLS on loopback, with a disposable CA and fictional mailbox."""

import json
import re
import socket
import ssl
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from tempfile import TemporaryDirectory
from typing import Any

import pytest
from jsonschema import Draft202012Validator

from bancartero.schema import schema
from bancartero.store import Store
from bancartero.watch import scan


def serve(listener: socket.socket, context: ssl.SSLContext, raw: bytes) -> list[str]:
    commands = []
    listener.settimeout(6)
    sock, _ = listener.accept()
    sock.settimeout(6)
    with context.wrap_socket(sock, server_side=True) as tls, tls.makefile("rb") as stream:
        tls.sendall(b"* OK fixture ready\r\n")
        while line := stream.readline():
            tag, command = line.rstrip().split(b" ", 1)
            op = command.split()[0].decode()
            commands.append(op)
            reply = b""
            match op:
                case "CAPABILITY":
                    reply = b"* CAPABILITY IMAP4rev1 X-GM-EXT-1 IDLE\r\n"
                case "LOGIN":
                    pass
                case "EXAMINE":
                    assert command == b'EXAMINE "[Gmail]/All Mail"'
                    reply = b"* 1 EXISTS\r\n* OK [UIDVALIDITY 99] stable\r\n* OK [UIDNEXT 8] next\r\n"
                case "STATUS":
                    reply = b'* STATUS "INBOX" (UIDVALIDITY 99 UIDNEXT 8)\r\n'
                case "UID":
                    if command.startswith(b"UID SEARCH "):
                        assert b"UNSEEN" not in command
                        reply = b"* SEARCH 7\r\n"
                    else:
                        assert command.startswith(b"UID FETCH 7 ") and b"BODY.PEEK[" in command
                        section = re.search(rb"BODY\.PEEK\[(HEADER)?\]", command)
                        assert section
                        part = section[1] or b""
                        data = raw.partition(b"\r\n\r\n")[0] + b"\r\n\r\n" if part else raw
                        reply = (
                            b"* 1 FETCH (UID 7"
                            + (
                                b" X-GM-MSGID 700 RFC822.SIZE " + str(len(raw)).encode()
                                if part
                                else b""
                            )
                            + b" BODY["
                            + part
                            + b"]<0> {"
                            + str(len(data)).encode()
                            + b"}\r\n"
                            + data
                            + b")\r\n"
                        )
                case "IDLE":
                    tls.sendall(b"+ idling\r\n* 2 EXISTS\r\n")
                    assert stream.readline() == b"DONE\r\n"
                case "LOGOUT":
                    reply = b"* BYE fixture done\r\n"
                case _:
                    raise AssertionError(op)
            tls.sendall(reply + tag + b" OK done\r\n")
            if op == "LOGOUT":
                break
    return commands


def test_readonly_wire(monkeypatch: pytest.MonkeyPatch) -> None:
    from replay import contexts, example

    from bancartero.imap import connect

    raw = example().body
    assert raw is not None
    with TemporaryDirectory() as tmp:
        server, client = contexts(tmp)
        monkeypatch.setattr(ssl, "create_default_context", lambda: client)
        with socket.socket() as listener, ThreadPoolExecutor(1) as pool:
            listener.bind(("127.0.0.1", 0))
            listener.listen()
            create = socket.create_connection

            def local(address: tuple[str, int], *args: Any, **kw: Any) -> socket.socket:
                assert address == ("imap.gmail.com", 993)
                return create(listener.getsockname(), *args, **kw)

            monkeypatch.setattr(socket, "create_connection", local)
            future = pool.submit(serve, listener, server, raw)
            with connect(
                "reader@example.invalid", "example-only", "[Gmail]/All Mail"
            ) as session:
                assert session.validity == 99 and session.next_uid() == 8
                assert session.uids(7, 7) == [7]
                header, size, mid = session.headers(7)
                assert header == raw.partition(b"\r\n\r\n")[0] + b"\r\n\r\n"
                assert (size, mid) == (len(raw), 700)
                assert session.body(7, size) == raw
                with Store(Path(tmp) / "events.sqlite") as store:
                    start = store.start("synthetic", session.validity, 6)
                    assert scan(session, store, start, 7) == {"parsed": 1}
                    [(payload,)] = store.db.execute("SELECT payload FROM events").fetchall()
                    item = json.loads(payload)
                    Draft202012Validator(schema(watch=True)).validate(item)
                    assert item["trust"] == "verified" and item["amount"] == "12450.00"
                    assert item["amount_raw"] == "12,450.00"
                    assert (
                        "Received:" not in payload and "reader@example.invalid" not in payload
                    )
                session.wait(5)
            commands = future.result(timeout=8)
            assert {"EXAMINE", "IDLE", "LOGOUT"} <= set(commands)
    assert not Path(tmp).exists()
