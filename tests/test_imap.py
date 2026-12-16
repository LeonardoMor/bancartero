import imaplib
import ssl
from unittest.mock import MagicMock, call

import pytest

from bancartero import imap

MAILBOX = "[Gmail]/All Mail"


@pytest.fixture
def client(monkeypatch: pytest.MonkeyPatch) -> MagicMock:
    factory = MagicMock()
    monkeypatch.setattr(imaplib, "IMAP4_SSL", factory)
    client: MagicMock = factory.return_value
    client.factory = factory
    client.login.return_value = ("OK", [b"authenticated"])
    client.select.return_value = ("OK", [b"3"])
    client.response.side_effect = lambda code: (code, [b"42"])
    return client


def test_readonly_scans(client: MagicMock) -> None:
    values = iter([b"42", b"42", b"8", b"42", b"10"])
    client.response.side_effect = lambda code: (code, [next(values)])
    with imap.connect("user", "secret", MAILBOX) as session:
        args, options = client.factory.call_args
        assert args == ("imap.gmail.com", 993)
        assert options["timeout"] > 0
        context = options["ssl_context"]
        assert context.check_hostname and context.verify_mode == ssl.CERT_REQUIRED
        client.login.assert_called_once_with("user", "secret")
        assert session.validity == 42
        assert session.next_uid() == 8
        assert session.next_uid() == 10
        client.uid.return_value = ("OK", [b"9 6 7"])
        assert session.uids(6, 9) == [6, 7, 9]
        client.uid.assert_called_once_with("SEARCH", "UID", "6:9")
        client.uid.return_value = ("OK", [b""])
        assert session.uids(10, 10) == []
    assert client.select.call_args_list == [call(MAILBOX, readonly=True)] * 3
    client.close.assert_not_called()
    client.expunge.assert_not_called()
    client.logout.assert_called_once()


HEADER = b"From: bank@example.org\r\n\r\n"
RAW = HEADER + b"notice"
MSGID = 18446744073709551615


def header_response(raw: bytes) -> list[object]:
    meta = f"3 (X-GM-MSGID {MSGID} RFC822.SIZE {len(raw) + 6} BODY[HEADER]<0> {{{len(raw)}}}"
    return [b"1 (FLAGS (\\Seen))", (meta.encode(), raw), b" UID 9)", b"5 (UID 11 FLAGS ())"]


def test_peek(client: MagicMock) -> None:
    with imap.connect("user", "secret", MAILBOX) as session:
        client.uid.return_value = ("OK", header_response(HEADER))
        assert session.headers(9) == (HEADER, len(RAW), MSGID)
        client.uid.assert_called_once_with(
            "FETCH", "9", "(UID RFC822.SIZE X-GM-MSGID BODY.PEEK[HEADER]<0.65537>)"
        )
        meta = f"3 (UID 9 BODY[]<0> {{{len(RAW)}}}".encode()
        client.uid.return_value = ("OK", [(meta, RAW), b")"])
        assert session.body(9, len(RAW)) == RAW
        client.uid.assert_called_with("FETCH", "9", f"(UID BODY.PEEK[]<0.{len(RAW)}>)")


@pytest.mark.parametrize("length", [65536, 65537])
def test_header_limit(client: MagicMock, length: int) -> None:
    raw = b"X: " + b"a" * (length - 7) + b"\r\n\r\n"
    client.uid.return_value = ("OK", header_response(raw))
    with imap.connect("user", "secret", MAILBOX) as session:
        assert session.headers(9) == (raw if length == 65536 else b"", length + 6, MSGID)


@pytest.mark.parametrize(
    "data",
    [
        [None],
        [],
        [b"2 (FLAGS ())"],
        [(b"2 (UID 9 BODY[]<0> {2}", b"hi")],
        [(b"2 (UID 8 BODY[]<0> {2}", b"hi"), b")"],
        [(b"2 (UID 9 BODY[]<0> {3}", b"hi"), b")"],
        [(b"2 (UID 9 BODY[]<1> {2}", b"hi"), b")"],
        [(b"2 (UID 9 BODY[]<0> {1}", b"h"), b")"],
        [(b"2 (UID 9 BODY[]<0> {3}", b"hey"), b")"],
        [(b"2 (UID 9 BODY[]<0> {2}", b"hi"), b" UID 9)"],
    ],
)
def test_incomplete_body(client: MagicMock, data: list[object]) -> None:
    client.uid.return_value = ("OK", data)
    with imap.connect("user", "secret", MAILBOX) as session, pytest.raises(imaplib.IMAP4.abort):
        session.body(9, 2)


@pytest.mark.parametrize(
    "fields",
    [
        b"UID 9",
        b"UID 9 RFC822.SIZE 90",
        b"UID 9 X-GM-MSGID 1",
        b"UID 9 RFC822.SIZE 1 X-GM-MSGID 2",
        b"UID 9 RFC822.SIZE 90 X-GM-MSGID 18446744073709551616",
    ],
)
def test_invalid_metadata(client: MagicMock, fields: bytes) -> None:
    meta = b"3 (" + fields + f" BODY[HEADER]<0> {{{len(HEADER)}}}".encode()
    client.uid.return_value = ("OK", [(meta, HEADER), b")"])
    with imap.connect("user", "secret", MAILBOX) as session, pytest.raises(imaplib.IMAP4.abort):
        session.headers(9)


def test_invalid_body_size_never_fetches(client: MagicMock) -> None:
    with imap.connect("user", "secret", MAILBOX) as session:
        for size in (0, -1, 1048577):
            with pytest.raises(imaplib.IMAP4.abort):
                session.body(9, size)
        client.uid.assert_not_called()


@pytest.mark.parametrize(
    "data", [[None], [], [b"8", b"9"], [b"7 9"], [b"8 8"], [b"8 10"], [b"+8"], [b"  "]]
)
def test_failed_search(client: MagicMock, data: list[bytes | None]) -> None:
    client.uid.return_value = ("OK", data)
    with imap.connect("user", "secret", MAILBOX) as session, pytest.raises(imaplib.IMAP4.abort):
        session.uids(8, 9)


@pytest.mark.parametrize(
    "code,value",
    [("UIDVALIDITY", b"43"), ("UIDNEXT", None), ("UIDNEXT", b"0"), ("UIDNEXT", b"4294967296")],
)
def test_scan_requires_same_mailbox_and_valid_boundary(
    client: MagicMock, code: str, value: bytes | None
) -> None:
    with imap.connect("user", "secret", MAILBOX) as session:
        client.response.side_effect = lambda name: (name, [value if name == code else b"42"])
        with pytest.raises(imaplib.IMAP4.abort):
            session.next_uid()


@pytest.mark.parametrize("method", ["select", "uid", "login"])
def test_failed_command(client: MagicMock, method: str) -> None:
    getattr(client, method).return_value = ("NO", [b"secret"])
    with (
        pytest.raises(ValueError if method in {"login", "select"} else imaplib.IMAP4.abort),
        imap.connect("user", "secret", MAILBOX) as session,
    ):
        session.uids(2, 3)
    client.logout.assert_called_once()


def test_idle_and_poll(client: MagicMock, monkeypatch: pytest.MonkeyPatch) -> None:
    sleep = MagicMock()
    monkeypatch.setattr("time.sleep", sleep)
    with imap.connect("user", "secret", MAILBOX) as session:
        client.capabilities = ("IDLE",)
        notifications = iter([("EXISTS", [b"7"]), ("EXISTS", [b"8"])])
        client.idle.return_value.__enter__.return_value = notifications
        session.wait(3600)
        client.idle.assert_called_once_with(duration=29 * 60)
        assert next(notifications) == ("EXISTS", [b"8"])
        client.idle.return_value.__exit__.assert_called_once()
        client.capabilities = ()
        session.wait(15)
        sleep.assert_called_once_with(15)


def test_partial_header(client: MagicMock) -> None:
    client.uid.return_value = ("OK", header_response(HEADER[:-2]))
    with imap.connect("user", "secret", MAILBOX) as session, pytest.raises(imaplib.IMAP4.abort):
        session.headers(9)


def test_invalid_fetch_token(client: MagicMock) -> None:
    client.uid.return_value = ("OK", [(b"3 (UID 9BODY[]<0> {2}", b"hi"), b")"])
    with imap.connect("user", "secret", MAILBOX) as session, pytest.raises(imaplib.IMAP4.abort):
        session.body(9, 2)


@pytest.mark.parametrize("exists", [None, b"-1", b"bad"])
def test_missing_mailbox_count(client: MagicMock, exists: bytes | None) -> None:
    client.select.return_value = ("OK", [exists])
    with pytest.raises(imaplib.IMAP4.abort), imap.connect("user", "secret", MAILBOX):
        pytest.fail("accepted invalid EXAMINE")


def test_bye_during_idle(client: MagicMock) -> None:
    client.capabilities = ("IDLE",)
    client.idle.return_value.__enter__.return_value = iter([("BYE", [b"expired"])])
    with imap.connect("user", "secret", MAILBOX) as session, pytest.raises(imaplib.IMAP4.abort):
        session.wait(60)


def test_disconnect_at_logout_closes_socket(client: MagicMock) -> None:
    client.logout.side_effect = imaplib.IMAP4.abort("EOF")
    with imap.connect("user", "secret", MAILBOX):
        pass
    client.shutdown.assert_called_once_with()


def test_login_failure_is_sanitized(client: MagicMock) -> None:
    client.login.side_effect = imaplib.IMAP4.error("secret")
    with pytest.raises(ValueError) as exc, imap.connect("user", "secret", MAILBOX):
        pytest.fail("login should fail")
    assert "secret" not in str(exc.value)
    client.logout.assert_called_once()
