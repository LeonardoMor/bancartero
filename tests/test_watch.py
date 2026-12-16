import imaplib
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
