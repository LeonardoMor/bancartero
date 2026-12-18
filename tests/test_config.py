import os
from pathlib import Path

import pytest


def config(tmp_path: Path) -> Path:
    secret = tmp_path / "secret"
    secret.write_text("example-only\n")
    secret.chmod(0o600)
    path = tmp_path / "settings.toml"
    path.write_text(f"""username="reader@example.invalid"
password_file="{secret}"
database="{tmp_path}/events.sqlite"
""")
    return path


@pytest.mark.parametrize("suffix", ["", "-journal", "-wal", "-shm"])
@pytest.mark.parametrize("source", ["password", "config"])
def test_database_collision(tmp_path: Path, suffix: str, source: str) -> None:
    from bancartero.config import load

    path = config(tmp_path)
    target = tmp_path / f"events.sqlite{suffix}"
    if source == "config":
        path = path.rename(target)
    else:
        path.write_text(path.read_text().replace(str(tmp_path / "secret"), str(target)))
    with pytest.raises(ValueError, match="invalid configuration"):
        load(path)


def test_missing_sidecar_through_symlink_parent(tmp_path: Path) -> None:
    from bancartero.config import load

    path = config(tmp_path)
    (tmp_path / "sub").mkdir()
    (tmp_path / "alias").symlink_to(tmp_path)
    path.write_text(path.read_text().replace("/secret", "/alias/sub/../events.sqlite-wal"))
    with pytest.raises(ValueError, match="invalid configuration"):
        load(path)


@pytest.mark.parametrize("name", ["settings.toml", "secret"])
def test_database_hardlink(tmp_path: Path, name: str) -> None:
    from bancartero.config import load

    path = config(tmp_path)
    (tmp_path / "events.sqlite-shm").hardlink_to(tmp_path / name)
    with pytest.raises(ValueError, match="invalid configuration"):
        load(path)


def test_gmail(tmp_path: Path) -> None:
    from bancartero.config import load

    settings = load(config(tmp_path))
    assert settings.mailbox == "[Gmail]/All Mail" and settings.interval == 1500
    assert settings.password() == "example-only" and "example-only" not in repr(settings)
    assert settings.database == tmp_path / "events.sqlite"
    assert "reader" not in settings.source


@pytest.mark.parametrize(
    "extra",
    [
        "tls=false",
        'host="mail.invalid"',
        'password="example-only"',
        "interval=true",
        "interval=4",
        "interval=1501",
        'mailbox="INBOX\\r\\nBAD"',
        'mailbox="*"',
        'mailbox=""',
        'mailbox="INBOX"\nprovider="imap"',
    ],
)
def test_bad_settings(tmp_path: Path, extra: str) -> None:
    from bancartero.config import load

    path = config(tmp_path)
    path.write_text(path.read_text() + extra)
    with pytest.raises(ValueError):
        load(path)


@pytest.mark.parametrize("bad", ["mode", "link", "fifo", "empty", "multi", "long"])
def test_secret(tmp_path: Path, bad: str) -> None:
    from bancartero.config import load

    settings = load(config(tmp_path))
    p = tmp_path / "secret"
    if bad == "mode":
        p.chmod(0o644)
    elif bad == "link":
        p.rename(tmp_path / "other")
        p.symlink_to(tmp_path / "other")
    elif bad == "fifo":
        p.unlink()
        os.mkfifo(p, 0o600)
    else:
        p.write_text({"multi": "test\nother", "empty": "", "long": "x" * 5000}[bad])
    with pytest.raises((ValueError, OSError)):
        settings.password()


def test_shared_secret(tmp_path: Path) -> None:
    from bancartero.config import read_secret

    config(tmp_path)
    assert read_secret(tmp_path / "secret") == "example-only"
