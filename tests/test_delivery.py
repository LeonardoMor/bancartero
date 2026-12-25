import errno
import json
import os
import sqlite3
import subprocess
import sys
from pathlib import Path
from unittest.mock import Mock

import pytest
from jsonschema import Draft202012Validator

from bancartero.parser import parse
from bancartero.schema import schema
from bancartero.store import ContinuityError, Store


@pytest.fixture
def paths(tmp_path: Path) -> tuple[Path, Path]:
    database = tmp_path / "state" / "events.sqlite"
    out = tmp_path / "out"
    out.mkdir(mode=0o700)
    rows = parse(Path("tests/fixtures/bac/purchase.mime").read_bytes())
    rows[0]["trust"] = "verified"  # Simulate the watcher after sender checks.
    with Store(database) as store:
        store.start("synthetic", 1, 0)
        store.commit(0, 1, "notice", rows)
    return database, out


def cli(database: Path, out: Path, *args: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [
            sys.executable,
            "-B",
            "-m",
            "bancartero",
            "deliver",
            "--database",
            str(database),
            "--out",
            str(out),
            *args,
        ],
        env={**os.environ, "PYTHONPATH": "src"},
        check=False,
        capture_output=True,
        text=True,
        timeout=8,
    )


def test_delivery(paths: tuple[Path, Path]) -> None:
    db, out = paths
    before = db.read_bytes()
    assert json.loads(cli(db, out, "--status").stdout) == {"pending": 1}
    assert db.read_bytes() == before
    assert not list(out.iterdir())
    result = cli(db, out)
    assert result.returncode == 0 and not result.stderr
    assert json.loads(result.stdout) == {"published": 1, "pending": 0}
    [file] = out.iterdir()
    assert file.stat().st_mode & 0o777 == 0o600
    item = json.loads(file.read_bytes())
    Draft202012Validator(schema(watch=True)).validate(item)
    assert file.name == item["event_id"] + ".json"
    assert item["merchant"] == "Example Market"
    assert item == json.loads(Path("examples/purchase.json").read_bytes())
    file.unlink()
    assert json.loads(cli(db, out).stdout) == {"published": 0, "pending": 0}
    assert not list(out.iterdir())


@pytest.mark.parametrize("problem", ["missing", "permissions", "alias", "overlap", "state"])
def test_refuse_unsafe_paths(paths: tuple[Path, Path], problem: str) -> None:
    db, out = paths
    if problem == "missing":
        out.rmdir()
    elif problem == "permissions":
        out.chmod(0o755)
    elif problem == "alias":
        alias = out.with_name("alias")
        alias.symlink_to(out)
        out = alias
    elif problem == "overlap":
        out = db.parent
    else:
        db.unlink()
    result = cli(db, out)
    assert result.returncode == 1 and not result.stdout
    assert str(out) not in result.stderr and "Example Market" not in result.stderr
    assert db.exists() == (problem != "state")
    assert not list(out.glob("*.json"))


def test_batches(paths: tuple[Path, Path]) -> None:
    from bancartero.delivery import deliver
    from bancartero.watch import hold

    db, out = paths
    with Store(db) as store:
        assert store.start("synthetic", 1, 0) == 1
        store.commit(1, 2, "review", hold("", "header_too_large") * 100)
    assert deliver(db, out) == {"published": 100, "pending": 1}
    assert deliver(db, out, status=True) == {"pending": 1}
    assert deliver(db, out) == {"published": 1, "pending": 0}
    assert len(list(out.glob("*.json"))) == 101
    with Store(db) as store:
        assert store.start("synthetic", 1, 0) == 2


def test_disk_full(paths: tuple[Path, Path], monkeypatch: pytest.MonkeyPatch) -> None:
    from bancartero.delivery import deliver

    db, out = paths

    def full(fd: int) -> None:
        raise OSError(errno.ENOSPC, "full")

    with monkeypatch.context() as m:
        m.setattr(os, "fsync", full)
        with pytest.raises(OSError):
            deliver(db, out)
    assert not list(out.iterdir())
    assert deliver(db, out) == {"published": 1, "pending": 0}


def test_consumer_crash(paths: tuple[Path, Path], monkeypatch: pytest.MonkeyPatch) -> None:
    from bancartero import delivery

    db, out = paths
    received: dict[str, bytes] = {}
    publish = delivery.publish

    def interrupted(directory: Path, event_id: str, data: bytes) -> None:
        publish(directory, event_id, data)
        file = directory / (event_id + ".json")
        received[event_id] = file.read_bytes()
        file.unlink()
        raise OSError("before publication commit")

    with monkeypatch.context() as m:
        m.setattr(delivery, "publish", interrupted)
        with pytest.raises(OSError):
            delivery.deliver(db, out)
    assert delivery.deliver(db, out)["published"] == 1
    [file] = out.iterdir()
    assert received == {file.stem: file.read_bytes()}


def test_existing_destination(paths: tuple[Path, Path]) -> None:
    from bancartero.delivery import deliver

    db, out = paths
    with Store(db) as store:
        [(key, payload)] = store.db.execute("SELECT event_id, payload FROM events")
    file = out / (key + ".json")
    file.symlink_to(db)
    with pytest.raises(OSError):
        deliver(db, out)
    file.unlink()
    file.touch(mode=0o600)
    file.write_bytes(b"conflict")
    with pytest.raises(ValueError):
        deliver(db, out)
    assert file.read_bytes() == b"conflict"
    file.write_bytes(payload.encode() + b"\n")
    original = file.stat().st_ino
    assert deliver(db, out)["published"] == 1
    assert file.stat().st_ino == original
    assert list(out.iterdir()) == [file]


@pytest.mark.parametrize("keep", [False, True])
def test_acknowledgment(paths: tuple[Path, Path], keep: bool) -> None:
    db, out = paths
    result = cli(db, out, *(["--keep-payloads"] if keep else []))
    assert result.returncode == 0
    [target] = out.iterdir()
    with Store(db) as store:
        assert store.start("synthetic", 1, 1) == 1
        assert store.db.execute("SELECT event_id FROM published").fetchall() == [(target.stem,)]
        store.commit(1, 2, "notice", [json.loads(target.read_bytes())])
        assert store.db.execute("SELECT count(*) FROM events").fetchone() == (int(keep),)
    target.unlink()
    assert json.loads(cli(db, out).stdout)["published"] == 0


def test_follow_retry(paths: tuple[Path, Path], monkeypatch: pytest.MonkeyPatch) -> None:
    from bancartero import delivery

    db, out = paths
    calls: list[int] = []
    publish = delivery.publish

    def sleep(delay: int) -> None:
        calls.append(delay)
        if len(calls) == 3:
            raise KeyboardInterrupt
        if len(calls) == 2:
            monkeypatch.setattr(delivery, "publish", publish)

    def fail(directory: Path, event_id: str, data: bytes) -> None:
        raise OSError("unavailable")

    monkeypatch.setattr(delivery, "publish", fail)
    monkeypatch.setattr(delivery, "sleep", sleep)
    with pytest.raises(KeyboardInterrupt):
        delivery.follow(db, out)
    assert calls == [5, 10, 5]
    assert delivery.deliver(db, out, status=True) == {"pending": 0}
    assert len(list(out.iterdir())) == 1


def test_follow_stops_on_schema_error(
    paths: tuple[Path, Path], monkeypatch: pytest.MonkeyPatch
) -> None:
    from bancartero import delivery

    db, out = paths
    with Store(db) as store, store.db:
        store.db.execute("ALTER TABLE events DROP COLUMN payload")
    monkeypatch.setattr(delivery, "sleep", lambda _: pytest.fail("retried broken schema"))
    with pytest.raises(sqlite3.OperationalError):
        delivery.follow(db, out)
    assert not list(out.iterdir())


@pytest.mark.parametrize("shared", [False, True])
def test_drain_retries_database_contention(
    paths: tuple[Path, Path], monkeypatch: pytest.MonkeyPatch, shared: bool
) -> None:
    from bancartero import delivery

    db, out = paths
    connect = sqlite3.connect

    def open_db(path: Path, *, autocommit: bool) -> sqlite3.Connection:
        uri = path.as_uri() + ("?cache=shared" if shared else "")
        return connect(uri, uri=True, timeout=0, autocommit=autocommit)

    wait = Mock(side_effect=KeyboardInterrupt)
    monkeypatch.setattr(sqlite3, "connect", open_db)
    monkeypatch.setattr(delivery, "sleep", wait)
    with Store(db) as writer:
        # Shared cache locks the checkpoint read; otherwise the ledger upgrade is busy.
        writer.db.execute("UPDATE checkpoint SET uid=uid")
        with pytest.raises(KeyboardInterrupt):
            delivery.drain(db, out, keep_payloads=False, expected_source="synthetic")
    wait.assert_called_once_with(5)
    assert not list(out.iterdir())


def test_webhook_cli(paths: tuple[Path, Path]) -> None:
    db, out = paths
    assert cli(db, out, "--webhook", "unused").returncode == 2
    assert cli(db, out, "--status", "--follow").returncode == 2
    assert "--webhook" in cli(db, out, "--help").stdout


def test_retry_survives_restart(
    paths: tuple[Path, Path], monkeypatch: pytest.MonkeyPatch
) -> None:
    from bancartero import delivery

    db, out = paths
    waits: list[int] = []

    def interrupted(delay: int) -> None:
        waits.append(delay)
        raise KeyboardInterrupt

    def fail(directory: Path, event_id: str, data: bytes) -> None:
        raise OSError("unavailable")

    with monkeypatch.context() as m:
        m.setattr(delivery, "sleep", interrupted)
        m.setattr(delivery, "publish", fail)
        for _ in range(2):
            with pytest.raises(KeyboardInterrupt):
                delivery.follow(db, out)
    assert waits == [5, 10]
    assert delivery.deliver(db, out)["published"] == 1
    with Store(db) as store:
        assert store.db.execute("SELECT count(*) FROM retry").fetchone() == (0,)


@pytest.mark.parametrize(
    "damage",
    [
        "CREATE TABLE retry (renamed TEXT PRIMARY KEY, delay INTEGER NOT NULL) STRICT",
        "CREATE TABLE retry (delay INTEGER NOT NULL, event_id TEXT PRIMARY KEY) STRICT",
        "CREATE TABLE retry (event_id TEXT, delay INTEGER NOT NULL) STRICT",
        "DROP TABLE published; CREATE TABLE published (event_id TEXT) STRICT",
    ],
)
def test_invalid_ledger_prevents_handoff(paths: tuple[Path, Path], damage: str) -> None:
    from bancartero.delivery import deliver

    db, out = paths
    with Store(db) as store, store.db:
        store.db.executescript(damage)
    before = db.read_bytes()
    assert deliver(db, out, status=True) == {"pending": 1}
    with pytest.raises(ContinuityError):
        deliver(db, out)
    assert not list(out.iterdir()) and db.read_bytes() == before


def test_ack_rollback(paths: tuple[Path, Path]) -> None:
    db, out = paths
    with Store(db) as store, store.db:
        store.db.execute("""CREATE TRIGGER crash BEFORE DELETE ON events
                        BEGIN SELECT RAISE(ABORT, 'crash'); END""")
    assert cli(db, out).returncode == 1
    [file] = out.iterdir()
    with Store(db) as store, store.db:
        assert not store.db.execute("SELECT 1 FROM published").fetchone()
        assert store.db.execute("SELECT event_id FROM events").fetchall() == [(file.stem,)]
        store.db.execute("DROP TRIGGER crash")
    assert json.loads(cli(db, out).stdout) == {"published": 1, "pending": 0}
    assert list(out.iterdir()) == [file]


def test_preview_queue(paths: tuple[Path, Path]) -> None:
    db, out = paths
    with Store(db) as store, store.db:
        store.db.execute("DROP TABLE published")  # Preview before the first file export.
    assert json.loads(cli(db, out, "--status").stdout) == {"pending": 1}
    assert json.loads(cli(db, out).stdout) == {"published": 1, "pending": 0}
    with Store(db) as store:
        assert store.start("synthetic", 1, 5) == 1


def test_follow_excludes_other_workers_during_sleep(
    paths: tuple[Path, Path], monkeypatch: pytest.MonkeyPatch
) -> None:
    from bancartero import delivery

    db, out = paths

    def sleep(delay: int) -> None:
        assert delivery.deliver(db, out, status=True) == {"pending": 0}
        with pytest.raises(BlockingIOError):
            delivery.deliver(db, out)
        raise KeyboardInterrupt

    monkeypatch.setattr(delivery, "sleep", sleep)
    with pytest.raises(KeyboardInterrupt):
        delivery.follow(db, out)
    assert delivery.deliver(db, out)["published"] == 0
