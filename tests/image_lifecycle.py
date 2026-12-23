"""Run via python -c inside the candidate, never copied into the image."""

import sys
from contextlib import nullcontext
from pathlib import Path
from time import sleep
from unittest.mock import patch

from bancartero.__main__ import main

RAW = (
    b"Received: from mail.example.invalid by mx.google.com with ESMTPS id example; "
    b"Tue, 15 Dec 2026 10:00:00 -0800 (PST)\r\n"
    b"Authentication-Results: mx.google.com; dkim=pass header.i=@baccredomatic.cr; "
    b"dmarc=pass header.from=baccredomatic.cr\r\n"
    + Path("/state/purchase.mime").read_bytes().replace(b"\n", b"\r\n")
)


class Mailbox:
    validity = 99
    next = 8 if "--once" in sys.argv or Path("/state/events.sqlite").exists() else 7

    def next_uid(self) -> int:
        return self.next

    def uids(self, first: int, last: int) -> list[int]:
        assert (first, last) == (7, 7) and "--once" not in sys.argv
        return [7]

    def headers(self, uid: int) -> tuple[bytes, int, int]:
        return RAW.partition(b"\r\n\r\n")[0] + b"\r\n\r\n", len(RAW), 700

    def body(self, uid: int, size: int) -> bytes:
        return RAW

    def wait(self, seconds: int) -> None:
        if self.next == 7:
            self.next = 8
            return
        Path("/state/ready").touch()
        sleep(seconds)


with patch("bancartero.watch.connect", return_value=nullcontext(Mailbox())):
    sys.exit(main())
