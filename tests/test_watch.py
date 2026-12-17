import imaplib
import json
from pathlib import Path
from types import TracebackType
from typing import Self

import pytest

from bancartero.config import Settings
from bancartero.mail import MAX_BYTES

RAW = Path("tests/fixtures/bac/purchase.mime").read_bytes().replace(b"\n", b"\r\n")
HEAD = RAW.partition(b"\r\n\r\n")[0] + b"\r\n\r\n"


class Fake:
    validity = 99

    def __init__(self) -> None:
        self.mail = {1: RAW}
        self.read: list[int] = []
        self.fetched: list[int] = []
        self.ranges: list[tuple[int, int]] = []
        self.disconnect = False

    def __enter__(self) -> Self:
        return self

    def __exit__(
        self,
        kind: type[BaseException] | None,
        value: BaseException | None,
        tb: TracebackType | None,
    ) -> None:
        pass

    def next_uid(self) -> int:
        return max(self.mail) + 1

    def uids(self, first: int, last: int) -> list[int]:
        self.ranges.append((first, last))
        return [uid for uid in sorted(self.mail) if first <= uid <= last]

    def headers(self, uid: int) -> tuple[bytes, int, int]:
        self.read.append(uid)
        b = self.mail[uid]
        return b.partition(b"\r\n\r\n")[0] + b"\r\n\r\n", len(b), 100 + uid

    def body(self, uid: int, size: int) -> bytes:
        self.fetched.append(uid)
        if self.disconnect:
            self.disconnect = False
            raise imaplib.IMAP4.abort("private")
        return self.mail[uid]

    def wait(self, seconds: int) -> None:
        raise KeyboardInterrupt


def test_domain_only_never_fetches_body() -> None:
    from bancartero import watch

    server = Fake()
    server.mail[1] = RAW.replace(b"NotificacionBAC@", b"new@")
    assert watch.read(server, 1)[1] == watch.hold("BAC", "unknown_sender")
    assert not server.fetched


@pytest.fixture
def setup(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> tuple[Fake, Settings]:
    from bancartero import watch

    secret = tmp_path / "secret"
    secret.write_text("example-only")
    secret.chmod(0o600)
    settings = Settings(
        "reader@example.invalid", secret, tmp_path / "state.sqlite", "INBOX", 60
    )
    server = Fake()
    monkeypatch.setattr(watch, "connect", lambda *_: server)
    monkeypatch.setattr(
        watch,
        "assess",
        lambda b: (
            ("", "")
            if b.startswith(b"Other:")
            else ("BAC", "unverified_sender" if b.startswith(b"Bad:") else "")
        ),
    )
    return server, settings


def test_restart_and_filters(
    setup: tuple[Fake, Settings], capsys: pytest.CaptureFixture[str]
) -> None:
    from bancartero import watch
    from bancartero.store import ContinuityError

    server, settings = setup
    watch.run(settings, once=True)
    assert server.read == []
    server.mail.update(
        {2: b"Other: 1\r\n" + RAW, 3: b"Bad: 1\r\n" + RAW, 4: RAW + b"z" * MAX_BYTES, 6: RAW}
    )
    watch.run(settings, once=True)
    watch.run(settings, once=True)
    assert server.read == [2, 3, 4, 6] and server.fetched == [6]
    assert "Example Market" not in capsys.readouterr().out
    server.validity = 100
    with pytest.raises(ContinuityError):
        watch.run(settings, once=True)
    assert server.fetched == [6]


def test_reconnect(
    setup: tuple[Fake, Settings],
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    from bancartero import watch

    server, settings = setup
    watch.run(settings, once=True)
    server.mail[2] = RAW
    server.disconnect = True
    delays: list[int] = []
    monkeypatch.setattr(watch, "sleep", delays.append)
    with pytest.raises(KeyboardInterrupt):
        watch.run(settings)
    assert delays == [1] and server.fetched == [2, 2]
    assert "private" not in capsys.readouterr().err
    watch.run(settings, once=True)
    assert server.fetched == [2, 2]


def test_preview(setup: tuple[Fake, Settings], capsys: pytest.CaptureFixture[str]) -> None:
    from bancartero import watch

    server, settings = setup
    watch.run(settings, history=(1, 1))
    assert server.fetched == [1] and not settings.database.exists()
    out = capsys.readouterr().out
    assert '"parsed": 1' in out and "Market" not in out


def test_bounded_scan(setup: tuple[Fake, Settings]) -> None:
    from bancartero import watch

    server, settings = setup
    watch.run(settings, once=True)
    server.mail[800] = RAW
    watch.run(settings, once=True)
    assert server.fetched == [800] and all(b - a < 500 for a, b in server.ranges)


def test_initial_failure_does_not_create_state(
    setup: tuple[Fake, Settings], monkeypatch: pytest.MonkeyPatch
) -> None:
    from bancartero import watch

    _, settings = setup

    def rejected(*args: str) -> None:
        raise ValueError("access denied")

    monkeypatch.setattr(watch, "connect", rejected)
    with pytest.raises(ValueError, match="access denied"):
        watch.run(settings, once=True)
    assert not settings.database.exists()


def test_uid_regression(setup: tuple[Fake, Settings]) -> None:
    from bancartero import watch
    from bancartero.store import ContinuityError, Store

    server, settings = setup
    server.mail[7] = RAW
    watch.run(settings, once=True)
    del server.mail[7]
    with pytest.raises(ContinuityError):
        watch.run(settings, once=True)
    assert not server.read and not server.fetched
    with Store(settings.database) as store:
        assert store.start(settings.source, server.validity, 0) == 7


@pytest.mark.parametrize(
    "assessment", [("BAC", ""), ("BAC", "unverified_sender"), ("Other", "")]
)
def test_refolded_header(monkeypatch: pytest.MonkeyPatch, assessment: tuple[str, str]) -> None:
    from bancartero import watch

    server = Fake()
    peek = b"X-Test: one two\r\n\tthree\r\n" + HEAD
    folded = b"X-Test: one\r\n  \ttwo three\r\n"
    server.mail[1] = folded + RAW
    monkeypatch.setattr(server, "headers", lambda uid: (peek, len(server.mail[1]), 101))
    monkeypatch.setattr(
        watch, "assess", {peek: ("BAC", ""), folded + HEAD: assessment}.__getitem__
    )
    _, [row] = watch.read(server, 1)
    if assessment == ("BAC", ""):
        assert (row["trust"], row["status"]) == ("verified", "parsed")
    else:
        assert [row] == watch.hold("BAC", "invalid_message")


@pytest.mark.parametrize("field", [b"DKIM-Signature: v=1;", b"Content-Type: text/plain;"])
def test_space_before_gmail_fold(field: bytes, monkeypatch: pytest.MonkeyPatch) -> None:
    from bancartero import watch

    server = Fake()
    original = RAW if field in RAW else field + b" x=example\r\n" + RAW
    peek = (
        original.replace(field + b" ", field + b"\r\n ").partition(b"\r\n\r\n")[0] + b"\r\n\r\n"
    )
    server.mail[1] = original.replace(field + b" ", field + b" \r\n\t")
    monkeypatch.setattr(server, "headers", lambda uid: (peek, len(server.mail[1]), 101))
    monkeypatch.setattr(watch, "assess", lambda h: ("BAC", ""))
    assert watch.read(server, 1)[1][0]["trust"] == "verified"


def test_inconsistent_messages_do_not_block_queue(
    setup: tuple[Fake, Settings],
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    from bancartero import watch
    from bancartero.store import Store

    server, settings = setup
    watch.run(settings, once=True)
    prefix = b"X-Test: private value\r\n"
    server.mail.update(
        {
            2: b"X-Test: private  value\r\n" + RAW,
            3: prefix + HEAD[:-2],
            4: b"X-Test: private\r\n" + b" " * 65536 + b"value\r\n" + RAW,
            5: prefix + RAW,
        }
    )
    monkeypatch.setattr(
        server, "headers", lambda uid: (prefix + HEAD, len(server.mail[uid]), uid)
    )
    watch.run(settings, once=True)
    watch.run(settings, once=True)
    assert server.fetched == [2, 3, 4, 5]
    out, err = capsys.readouterr()
    assert out.splitlines() == ["{}", '{"needs_review": 3, "parsed": 1}', "{}"] and not err
    with Store(settings.database) as store:
        rows = [
            json.loads(p)
            for (p,) in store.db.execute("SELECT payload FROM events ORDER BY rowid")
        ]
    for row in rows[:3]:
        del row["event_id"]
        assert [row] == watch.hold("BAC", "invalid_message")
    assert rows[3]["trust"] == "verified"


def test_login_subject_transport(monkeypatch: pytest.MonkeyPatch) -> None:
    from test_trust import AUTH, MX, TOP

    from bancartero import watch
    from bancartero.parser import parse

    auth = TOP + MX + AUTH.replace(b"baccredomatic.cr", b"promerica.fi.cr")
    subject = "Notificación de inicio de sesión".encode("latin-1")
    preview = subject.decode("utf-8", "replace").encode()
    full = (
        auth
        + b"From: info@promerica.fi.cr\r\nSubject: "
        + subject
        + b"\r\nContent-Type: text/html; charset=iso-8859-1\r\n\r\n"
    )
    body = (
        "<p>Inicio de sesión se ha realizado exitosamente.</p>Dispositivo: Ejemplo "
        "Realizado en: Promerica Móvil Fecha/Hora: 03-03-2026 14:07"
    ).encode("latin-1")
    server = Fake()
    server.mail[1] = full + body
    peek = full.replace(subject, preview)
    monkeypatch.setattr(server, "headers", lambda uid: (peek, len(server.mail[1]), 101))
    [offline] = parse(server.mail[1])
    assert offline["status"] == "ignored" and offline["trust"] == "unverified"
    assert (
        parse(server.mail[1].replace(b"\xf3n de inicio", b"\xf1n de inicio"))[0]["status"]
        == "needs_review"
    )
    assert watch.read(server, 1)[1] == [{**offline, "trust": "verified"}]
    for raw in (
        full + body + b" Monto: CRC 100",
        full + b"unrecognized",
        full.replace(b"dkim=pass", b"dkim=fail") + body,
        full.replace(b"Subject: ", b"Subject:  ") + body,
        full.replace(b"reader@", b"other@") + body,
    ):
        server.mail[1] = raw
        assert watch.read(server, 1)[1] == watch.hold("Promerica", "invalid_message")


def test_candidate(setup: tuple[Fake, Settings]) -> None:
    from bancartero import watch

    server, _ = setup
    assert watch.read(server, 1)[1][0]["trust"] == "verified"
    server.mail[2] = HEAD + b"\x00"
    assert watch.read(server, 2)[1][0]["reason"] == "invalid_message"
    server.mail[3] = b"Bad: yes\r\n" + RAW
    [row] = watch.read(server, 3)[1]
    assert (
        row["trust"] == "unverified" and row["status"] == "needs_review" and "amount" not in row
    )
    server.headers = lambda uid: (HEAD, len(RAW), 12)  # type: ignore[method-assign]
    with pytest.raises(imaplib.IMAP4.abort):
        watch.read(server, 3)


def test_cosigned_mail_with_quoted_envelope() -> None:
    from test_trust import DUAL, MX

    from bancartero import watch

    auth = (
        DUAL.replace(b"amazonses.com", b"provider.invalid")
        .replace(
            b"bounce@example.invalid designates 192.0.2.1)",
            b"bounce=123@example.invalid designates 192.0.2.1 as permitted sender)",
        )
        .replace(
            b"smtp.mailfrom=bounce@example.invalid",
            b'smtp.mailfrom="bounce=123@example.invalid"',
        )
    )
    server = Fake()
    server.mail[1] = MX + auth + RAW
    assert watch.read(server, 1)[1][0]["trust"] == "verified"
    for bad in (
        auth.replace(b'"bounce=123', b'"bounce=999'),
        auth.replace(b'invalid";', b"invalid;"),
        auth.replace(b"bounce=123", b"bounce=123 dkim=fail"),
        auth.replace(b"spf=pass", b"spf=fail"),
        auth.replace(b"@baccredomatic.cr", b"@unrelated.invalid"),
        auth.replace(b"dmarc=pass", b"dmarc=fail"),
    ):
        server.mail[2] = MX + bad + RAW
        assert watch.read(server, 2)[1] == watch.hold("BAC", "unverified_sender")
    assert server.fetched == [1]
