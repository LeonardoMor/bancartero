"""Gmail-only watcher configuration. Host, TLS and receiver trust are not knobs."""

import os
import re
import stat
import tomllib
from dataclasses import dataclass
from hashlib import sha256
from pathlib import Path


@dataclass(frozen=True)
class Settings:
    username: str
    password_file: Path
    database: Path
    mailbox: str
    interval: int

    @property
    def source(self) -> str:
        return sha256(f"gmail\0{self.username}\0{self.mailbox}".encode()).hexdigest()

    def password(self) -> str:
        return read_secret(self.password_file)


def read_secret(path: Path) -> str:
    # Inspect the opened file, not a path that can change between stat and read.
    fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
    with os.fdopen(fd, "rb") as stream:
        info = os.fstat(fd)
        if (
            not stat.S_ISREG(info.st_mode)
            or info.st_uid != os.geteuid()
            or stat.S_IMODE(info.st_mode) not in (0o400, 0o600)
        ):
            raise ValueError("unsafe secret")
        value = stream.read(4097).removesuffix(b"\n")
    if not re.fullmatch(rb"[!-~]{1,4095}", value):
        raise ValueError("invalid secret")
    return value.decode("ascii")


def check_input(path: Path, database: Path) -> None:
    source = path.resolve()
    for suffix in ("", "-journal", "-wal", "-shm"):
        target = database.with_name(database.name + suffix).resolve()
        try:
            if target == source or target.samefile(source):
                raise ValueError("invalid configuration")
        except FileNotFoundError:
            continue


def load(path: Path) -> Settings:
    with path.open("rb") as f:
        values = tomllib.load(f)
    username = values.pop("username", None)
    mailbox = values.pop("mailbox", "[Gmail]/All Mail")
    interval = values.pop("interval", 1500)
    password = values.pop("password_file", None)
    database = values.pop("database", None)
    if (
        values
        or not isinstance(username, str)
        or not re.fullmatch(r"[A-Za-z0-9._+-]+@[A-Za-z0-9.-]+", username)
        or not isinstance(mailbox, str)
        or not re.fullmatch(r"[A-Za-z0-9_\[\]/. -]{1,255}", mailbox)
        or mailbox != mailbox.strip()
        or type(interval) is not int
        or not 5 <= interval <= 1500
        or not isinstance(password, str)
        or not isinstance(database, str)
        or not Path(password).is_absolute()
        or not Path(database).is_absolute()
    ):
        raise ValueError("invalid configuration")
    db = Path(database)
    check_input(path, db)
    check_input(Path(password), db)
    return Settings(username, Path(password), db, mailbox, interval)
