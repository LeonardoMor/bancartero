import json
import os
import sqlite3
from collections.abc import Iterator
from contextlib import closing
from hashlib import sha256
from pathlib import Path
from tempfile import TemporaryDirectory

import pytest

from bancartero.events import Event
from bancartero.store import ContinuityError, Store


@pytest.fixture
def path() -> Iterator[Path]:
    with TemporaryDirectory(dir=os.getenv("TMPDIR")) as tmp:
        yield Path(tmp) / "private" / "state.db"
    assert not Path(tmp).exists()


@pytest.mark.parametrize("suffix", ["-journal", "-wal", "-shm"])
def test_orphaned_sidecar(path: Path, suffix: str) -> None:
    path.parent.mkdir(mode=0o700)
    sidecar = path.with_name(path.name + suffix)
    sidecar.touch(mode=0o600)
    sidecar.write_bytes(b"prior state")
    before = sidecar.stat()
    with pytest.raises(ContinuityError), Store(path):
        pytest.fail("opened a new database despite surviving state")
    assert not path.exists()
    assert sidecar.stat().st_ctime_ns == before.st_ctime_ns
    assert sidecar.read_bytes() == b"prior state"


def test_restart_and_reset(path: Path) -> None:
    with Store(path) as store:
        assert store.start("inbox", 1, 10) == 10
    with Store(path) as store:
        for source, validity in [("other", 1), ("inbox", 2)]:
            with pytest.raises(ContinuityError):
                store.start(source, validity, 100)
            with pytest.raises(ContinuityError):
                store.commit(10, 11, "", [])
        assert store.start("inbox", 1, 100) == 10


ROW: Event = {"event_id": "offline", "amount": "1.00", "template": "card.v1"}


def records(path: Path) -> dict[str, Event]:
    with closing(sqlite3.connect(path)) as db:
        rows = db.execute("SELECT event_id, payload FROM events")
        return {key: json.loads(data) for key, data in rows}


@pytest.mark.parametrize(
    "damage",
    [
        "DELETE FROM checkpoint",
        "DROP TABLE checkpoint",
        "DROP TABLE events",
        "DROP TABLE published",
        "DROP TABLE retry",
        "DROP TABLE checkpoint; DROP TABLE events",
    ],
)
def test_partial_state_is_never_reinitialized(path: Path, damage: str) -> None:
    with Store(path) as store:
        store.start("inbox", 1, 0)
        store.commit(0, 1, "a", [ROW])
        assert store.start("inbox", 1, 100) == 1
        with closing(sqlite3.connect(path)) as db:
            db.executescript(damage)
        before = path.read_bytes()
        with pytest.raises(ContinuityError):
            store.start("inbox", 1, 100)
        with pytest.raises(ContinuityError):
            store.commit(1, 2, "", [])
    with Store(path) as store, pytest.raises(ContinuityError):
        store.start("inbox", 1, 100)
    assert path.read_bytes() == before


def test_existing_empty_file_is_not_a_new_store(path: Path) -> None:
    path.parent.mkdir(mode=0o700)
    path.touch(mode=0o600)
    with Store(path) as store, pytest.raises(ContinuityError):
        store.start("inbox", 1, 100)
    assert path.read_bytes() == b""


def test_equal_rows_replay_and_template_change(path: Path) -> None:
    with Store(path) as store:
        store.start("inbox", 1, 0)
        store.commit(0, 1, "a", [ROW, ROW])
        store.commit(1, 2, "a", [ROW, ROW])
        store.commit(2, 3, "a", [ROW | {"template": "card.v2"}])
        store.commit(3, 4, "b", [ROW])
    ids = [sha256(key).hexdigest() for key in (b"a\x000", b"a\x001", b"b\x000")]
    assert records(path) == {key: ROW | {"event_id": key} for key in ids}
    assert ROW["event_id"] == "offline"


def test_stale_writer_and_gaps(path: Path) -> None:
    with Store(path) as first, Store(path) as stale:
        first.start("inbox", 1, 0)
        stale.start("inbox", 1, 0)
        first.commit(0, 5, "", [])
        for previous, uid in [(0, 6), (5, 5), (5, 4)]:
            with pytest.raises(ContinuityError):
                stale.commit(previous, uid, "a", [ROW])
    assert not records(path)
    with Store(path) as store:
        assert store.start("inbox", 1, 10) == 5


def test_failure_on_second_insert_rolls_back_checkpoint_and_first_row(path: Path) -> None:
    with Store(path) as store:
        store.start("inbox", 1, 0)
        with closing(sqlite3.connect(path)) as db:
            db.execute("""CREATE TRIGGER crash BEFORE INSERT ON events
                WHEN EXISTS (SELECT 1 FROM events)
                BEGIN SELECT RAISE(ABORT, 'crash'); END""")
        with pytest.raises(sqlite3.IntegrityError, match="crash"):
            store.commit(0, 1, "a", [ROW, ROW])
        assert store.start("inbox", 1, 10) == 0
    assert not records(path)


def test_private_storage(path: Path) -> None:
    with Store(path) as store:
        store.start("inbox", 1, 0)
    assert path.parent.stat().st_mode & 0o777 == 0o700
    assert path.stat().st_mode & 0o777 == 0o600
    path.chmod(0o640)
    with pytest.raises(PermissionError), Store(path):
        pass
    path.chmod(0o600)
    path.parent.chmod(0o755)
    with pytest.raises(PermissionError), Store(path):
        pass


def test_symlinks(path: Path) -> None:
    path.parent.mkdir(mode=0o700)
    alias = path.parent.with_name("alias")
    alias.symlink_to(path.parent)
    with pytest.raises(PermissionError), Store(alias / path.name):
        pass
    journal = path.with_name("state.db-journal")
    journal.symlink_to(path.with_name("missing"))
    with pytest.raises(PermissionError), Store(path):
        pass
    journal.unlink()
    assert not path.exists()
    path.symlink_to(path.with_name("missing"))
    with pytest.raises(PermissionError), Store(path):
        pass
    assert not path.exists()


def test_foreign_owner(path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    with Store(path):
        pass
    monkeypatch.setattr("os.geteuid", lambda: -1)
    with pytest.raises(PermissionError), Store(path):
        pass
