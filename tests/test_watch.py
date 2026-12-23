import imaplib
import json
import signal
from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import replace
from pathlib import Path
from threading import Event, Thread
from types import TracebackType
from typing import Self
from unittest.mock import Mock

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


@pytest.fixture
def queued(setup: tuple[Fake, Settings], tmp_path: Path) -> tuple[Fake, Settings]:
    from bancartero import watch

    server, settings = setup
    settings = replace(settings, database=tmp_path / "state" / "events.sqlite")
    watch.run(settings, once=True)
    server.mail[2] = RAW
    watch.run(settings, once=True)
    return server, settings


@pytest.mark.parametrize("offline", [False, True])
def test_combined_drain_during_reconnect(
    queued: tuple[Fake, Settings],
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
    offline: bool,
) -> None:
    from time import monotonic, sleep

    from bancartero import delivery, imap, service, watch
    from bancartero.store import Store

    server, settings = queued
    out = tmp_path / "out"
    out.mkdir(mode=0o700)
    server.mail[3] = RAW
    server.disconnect = True

    factory = Mock()
    monkeypatch.setattr(imaplib, "IMAP4_SSL", factory)
    monkeypatch.setattr(watch, "connect", imap.connect)
    if offline:
        with Store(settings.database) as store, store.db:
            store.db.execute("UPDATE checkpoint SET validity=4294967295, uid=4294967295")
        factory.side_effect = OSError
    else:
        factory.return_value.login.return_value = ("OK", [])
        monkeypatch.setattr(imap, "Session", Mock(return_value=server))

    def disconnected(delay: int) -> None:
        deadline = monotonic() + 3
        while not list(out.glob("*.json")):
            assert monotonic() < deadline
            sleep(0.01)
        with pytest.raises(BlockingIOError):
            delivery.deliver(settings.database, out)
        raise KeyboardInterrupt

    backoff = Mock(side_effect=disconnected)
    monkeypatch.setattr(watch, "sleep", backoff)
    with pytest.raises(KeyboardInterrupt):
        service.serve(settings, out)
    backoff.assert_called_once_with(1)
    assert delivery.deliver(settings.database, out) == {"published": 0, "pending": 0}
    assert len(list(out.glob("*.json"))) == 1


def test_combined_commits_preview_ledger_before_starting(
    queued: tuple[Fake, Settings], monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    from bancartero import service, watch
    from bancartero.store import Store

    _, settings = queued
    out = tmp_path / "out"
    out.mkdir(mode=0o700)
    with Store(settings.database) as store, store.db:
        store.db.execute("DROP TABLE published")

    class Publisher(Thread):
        def start(self) -> None:
            with Store(settings.database, existing=True) as check:
                assert check.db.execute("SELECT event_id FROM published").fetchall() == []
            raise KeyboardInterrupt

    monkeypatch.setattr(service, "Thread", Publisher)
    monkeypatch.setattr(watch, "connect", lambda *_: pytest.fail("IMAP before publisher"))
    with pytest.raises(KeyboardInterrupt):
        service.serve(settings, out)


def test_combined_rejects_wrong_source_before_publishing(
    queued: tuple[Fake, Settings], tmp_path: Path
) -> None:
    from bancartero import service
    from bancartero.store import ContinuityError

    _, settings = queued
    out = tmp_path / "out"
    out.mkdir(mode=0o700)
    with pytest.raises(ContinuityError):
        service.serve(replace(settings, mailbox="other"), out)
    assert not list(out.iterdir())


@pytest.mark.parametrize(
    "damage",
    [
        "ALTER TABLE checkpoint DROP COLUMN validity; ALTER TABLE checkpoint DROP COLUMN uid",
        "UPDATE checkpoint SET validity=0",
        "DROP TABLE published; UPDATE checkpoint SET validity=0",
        "UPDATE checkpoint SET validity=4294967296",
        "UPDATE checkpoint SET validity='99'",
        "UPDATE checkpoint SET uid=-1",
        "UPDATE checkpoint SET uid=4294967296",
        "UPDATE checkpoint SET uid=2.5",
        "INSERT INTO checkpoint SELECT * FROM checkpoint",
        "DROP TABLE events",
        "ALTER TABLE events DROP COLUMN payload",
        "ALTER TABLE published ADD COLUMN extra TEXT",
        "CREATE TABLE retry (renamed TEXT PRIMARY KEY, delay INTEGER NOT NULL) STRICT",
    ],
)
def test_combined_rejects_broken_state_before_starting(
    queued: tuple[Fake, Settings], monkeypatch: pytest.MonkeyPatch, tmp_path: Path, damage: str
) -> None:
    from bancartero import service, watch
    from bancartero.store import ContinuityError, Store

    _, settings = queued
    out = tmp_path / "out"
    out.mkdir(mode=0o700)
    with Store(settings.database) as store, store.db:
        store.db.executescript("""
            ALTER TABLE checkpoint RENAME TO prior;
            CREATE TABLE checkpoint (id, source, validity, uid);
            INSERT INTO checkpoint SELECT * FROM prior;
            DROP TABLE prior;
        """)
        store.db.executescript(damage)
    before = settings.database.read_bytes()

    class Publisher(Thread):
        def start(self) -> None:
            pytest.fail("publisher started with broken state")

    monkeypatch.setattr(service, "Thread", Publisher)
    monkeypatch.setattr(watch, "connect", lambda *_: pytest.fail("attempted IMAP"))
    with pytest.raises(ContinuityError):
        service.serve(settings, out)
    assert settings.database.read_bytes() == before and not list(out.iterdir())


@contextmanager
def inherited_signals() -> Iterator[None]:
    def unexpected(*args: object) -> None:
        pytest.fail("inherited SIGTERM handler called")

    previous_int = signal.signal(signal.SIGINT, signal.SIG_IGN)
    previous_term = signal.signal(signal.SIGTERM, unexpected)
    try:
        yield
        assert signal.getsignal(signal.SIGINT) == signal.SIG_IGN
        assert signal.getsignal(signal.SIGTERM) is unexpected
    finally:
        signal.signal(signal.SIGINT, previous_int)
        signal.signal(signal.SIGTERM, previous_term)


@pytest.mark.parametrize("signum", [signal.SIGINT, signal.SIGTERM])
def test_combined_interrupt_during_preflight(
    queued: tuple[Fake, Settings], monkeypatch: pytest.MonkeyPatch, tmp_path: Path, signum: int
) -> None:
    from bancartero import service

    _, settings = queued

    def interrupt(self: Settings) -> str:
        signal.raise_signal(signum)
        pytest.fail("startup interrupt lost")

    monkeypatch.setattr(Settings, "password", interrupt)
    with inherited_signals(), pytest.raises(KeyboardInterrupt):
        service.serve(settings, tmp_path / "out")


def test_combined_rechecks_source_after_database_replacement(
    queued: tuple[Fake, Settings], monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    from bancartero import delivery, service, watch
    from bancartero.store import Store

    server, settings = queued
    replacement = settings.database.rename(tmp_path / "other.sqlite")
    settings = replace(settings, mailbox="other")
    with Store(settings.database) as store:
        store.start(settings.source, server.validity, 0)
    out = tmp_path / "out"
    out.mkdir(mode=0o700)

    class SwapAfterEmptyBatch(Event):
        def wait(self, timeout: float | None = None) -> bool:
            replacement.replace(settings.database)
            return False

    publish = Mock(side_effect=ValueError)
    monkeypatch.setattr(delivery, "publish", publish)
    monkeypatch.setattr(service, "Event", SwapAfterEmptyBatch)
    monkeypatch.setattr(watch, "run", lambda *args, **kwargs: Event().wait(3))
    with inherited_signals(), pytest.raises(RuntimeError, match="publisher stopped"):
        service.serve(settings, out)
    assert not replacement.exists()
    publish.assert_not_called()
    assert delivery.deliver(settings.database, out, status=True) == {"pending": 1}


@pytest.mark.parametrize("cleanup_error", [None, ValueError, imaplib.IMAP4.abort])
def test_combined_fatal_delivery_interrupts_idle_watcher(
    queued: tuple[Fake, Settings],
    monkeypatch: pytest.MonkeyPatch,
    cleanup_error: type[Exception] | None,
) -> None:
    from urllib.parse import urlsplit

    from bancartero import service, watch
    from bancartero.webhook import Webhook

    server, settings = queued
    idle = Event()
    saw_idle = interrupted = False

    def wait(seconds: int) -> None:
        nonlocal interrupted
        try:
            idle.set()
            Event().wait(3)
        except KeyboardInterrupt:
            signal.raise_signal(signal.SIGTERM)  # Already unwinding, before serve() joins.
            interrupted = True
            if cleanup_error:
                raise cleanup_error("watcher cleanup failed") from None
            raise
        pytest.fail("publisher did not interrupt IDLE")

    def fail(self: Webhook, event_id: str, data: bytes) -> bool:
        nonlocal saw_idle
        saw_idle = idle.wait(2)
        raise ValueError("private failure")

    monkeypatch.setattr(server, "wait", wait)
    monkeypatch.setattr(Webhook, "send", fail)
    monkeypatch.setattr(watch, "sleep", lambda _: pytest.fail("retried after interrupt"))
    target = Webhook(urlsplit("https://example.invalid"), b"x" * 32, 1, frozenset())
    expected = (
        pytest.raises(ValueError, match="watcher cleanup failed")
        if cleanup_error is ValueError
        else pytest.raises(RuntimeError, match="^publisher stopped$")
    )
    with inherited_signals(), expected:
        service.serve(settings, target)
    assert saw_idle and interrupted


@pytest.mark.parametrize("phase", ["handoff", "decode", "logout"])
def test_combined_stops_between_handoffs_during_cleanup(
    queued: tuple[Fake, Settings],
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
    phase: str,
) -> None:
    from bancartero import delivery, imap, service, watch
    from bancartero.store import ContinuityError, Store

    server, settings = queued
    server.mail[3] = RAW
    watch.run(settings, once=True)
    with Store(settings.database) as store:
        (first,), (second,) = store.db.execute("SELECT event_id FROM events ORDER BY rowid")
    out = tmp_path / "out"
    out.mkdir(mode=0o700)
    publishing, release, finished = Event(), Event(), Event()
    publish = delivery.publish

    class BatchStore(Store):
        def __exit__(self, *args: object) -> None:
            super().__exit__(*args)
            finished.set()

    def in_flight(directory: Path, event_id: str, data: bytes) -> None:
        publishing.set()
        if release.wait(3):
            publish(directory, event_id, data)

    def prepare(payload: str) -> object:
        item = json.loads(payload)
        if item["event_id"] == second:
            publishing.set()
            release.wait(3)
        return item

    def cleanup() -> None:
        release.set()
        assert finished.wait(2)  # DONE or LOGOUT still outstanding when the batch ends.

    def wait(seconds: int) -> None:
        assert publishing.wait(2)
        try:
            signal.raise_signal(signal.SIGTERM)
        except KeyboardInterrupt:
            cleanup()
            raise imaplib.IMAP4.abort from None
        pytest.fail("watcher did not stop")

    def login(username: str, password: str) -> tuple[str, list[bytes]]:
        assert publishing.wait(2)
        return "OK", []

    if phase == "logout":
        client = Mock()
        client.login.side_effect = login
        client.select.return_value = ("OK", [b"3"])
        client.response.return_value = ("OK", [b"100"])  # Changed UIDVALIDITY.
        client.logout.side_effect = cleanup
        monkeypatch.setattr(imaplib, "IMAP4_SSL", Mock(return_value=client))
        monkeypatch.setattr(watch, "connect", imap.connect)
    else:
        monkeypatch.setattr(server, "wait", wait)
    monkeypatch.setattr(watch, "sleep", lambda _: pytest.fail("retried after interrupt"))
    monkeypatch.setattr(delivery, "Store", BatchStore)
    if phase == "decode":
        decoder = Mock(wraps=json)
        decoder.loads.side_effect = prepare
        monkeypatch.setattr(delivery, "json", decoder)
    else:
        monkeypatch.setattr(delivery, "publish", in_flight)
    error = ContinuityError if phase == "logout" else KeyboardInterrupt
    with inherited_signals(), pytest.raises(error):
        service.serve(settings, out)
    assert list(out.iterdir()) == [out / f"{first}.json"]
    with Store(settings.database) as store:
        assert store.db.execute("SELECT event_id FROM published").fetchall() == [(first,)]
        assert store.db.execute("SELECT event_id FROM events").fetchall() == [(second,)]


@pytest.mark.parametrize(
    "first, second", [(signal.SIGINT, signal.SIGTERM), (signal.SIGTERM, signal.SIGINT)]
)
@pytest.mark.parametrize("fail_during_join", [False, True])
def test_combined_holds_lock_during_interrupted_shutdown(
    queued: tuple[Fake, Settings],
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
    first: int,
    second: int,
    fail_during_join: bool,
) -> None:
    from bancartero import delivery, service

    server, settings = queued
    out = tmp_path / "out"
    out.mkdir(mode=0o700)
    publishing = Event()
    release = Event()
    publish = delivery.publish

    def in_flight(directory: Path, event_id: str, data: bytes) -> None:
        publishing.set()
        if release.wait(3):
            if fail_during_join:
                raise ValueError("private failure")
            publish(directory, event_id, data)

    def wait(seconds: int) -> None:
        assert publishing.wait(2)
        signal.raise_signal(first)
        pytest.fail("watcher did not stop")

    class Publisher(Thread):
        def join(self, timeout: float | None = None) -> None:
            try:
                signal.raise_signal(second)
                with pytest.raises(BlockingIOError):
                    delivery.deliver(settings.database, out)
            except KeyboardInterrupt:
                pytest.fail("second interrupt aborted publisher join")
            finally:
                release.set()
                super().join(timeout)

    monkeypatch.setattr(server, "wait", wait)
    monkeypatch.setattr(delivery, "publish", in_flight)
    monkeypatch.setattr(service, "Thread", Publisher)
    with inherited_signals(), pytest.raises((KeyboardInterrupt, RuntimeError)) as caught:
        service.serve(settings, out)
    if fail_during_join:
        assert isinstance(caught.value, RuntimeError)
        assert str(caught.value) == "publisher stopped"
        assert delivery.deliver(settings.database, out, status=True) == {"pending": 1}
        return
    assert isinstance(caught.value, KeyboardInterrupt)
    assert len(list(out.glob("*.json"))) == 1
    assert delivery.deliver(settings.database, out) == {"published": 0, "pending": 0}


def test_combined_defers_interrupt_until_publisher_started(
    queued: tuple[Fake, Settings], monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    from bancartero import service

    server, settings = queued
    out = tmp_path / "out"
    out.mkdir(mode=0o700)
    started = False

    class Publisher(Thread):
        def start(self) -> None:
            nonlocal started
            signal.raise_signal(signal.SIGINT)
            super().start()
            started = True

    monkeypatch.setattr(service, "Thread", Publisher)
    monkeypatch.setattr(server, "wait", lambda _: pytest.fail("startup interrupt lost"))
    with inherited_signals(), pytest.raises(KeyboardInterrupt):
        service.serve(settings, out)
    assert started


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

    def rejected(*args: object) -> None:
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
