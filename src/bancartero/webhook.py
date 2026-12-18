"""Direct, signed delivery of one watcher event."""

import hmac
import json
import re
import tomllib
from contextlib import closing
from dataclasses import dataclass, field
from http.client import HTTPConnection, HTTPException, HTTPResponse, HTTPSConnection
from io import BufferedReader
from ipaddress import ip_address
from pathlib import Path
from threading import TIMEOUT_MAX
from typing import Self
from urllib.parse import SplitResult, urlsplit

from .config import check_input, read_secret

_STATUSES = ("parsed", "needs_review", "ignored")


class _FramedReader(BufferedReader):
    def readline(self, size: int | None = -1, /) -> bytes:
        line = super().readline(size)
        # http.client accepts EOF as the empty line terminating headers and trailers.
        if not line.endswith(b"\r\n"):
            raise HTTPException("incomplete acknowledgment")
        return line


class _Acknowledgment(HTTPResponse):
    def begin(self) -> None:
        # Replace the untouched socket buffer; stacking readers stalls keep-alive.
        if self.headers is None:
            self.fp = _FramedReader(self.fp.detach())
        super().begin()


@dataclass(frozen=True)
class Webhook:
    url: SplitResult = field(repr=False)
    secret: bytes = field(repr=False)
    timeout: int
    statuses: frozenset[str]

    @classmethod
    def load(cls, path: Path, database: Path) -> Self:
        check_input(path, database)
        with path.open("rb") as stream:
            values = tomllib.load(stream)
        url = values.pop("url", None)
        secret_file = values.pop("secret_file", None)
        timeout = values.pop("timeout", 10)
        statuses = values.pop("statuses", list(_STATUSES))
        if (
            values
            or not isinstance(url, str)
            or not re.fullmatch(r"[!-~]+", url)
            or "#" in url
            or "\\" in url
            or not isinstance(secret_file, str)
            or not Path(secret_file).is_absolute()
            or type(timeout) is not int
            or not 1 <= timeout <= TIMEOUT_MAX
            or not isinstance(statuses, list)
            or not statuses
            or any(status not in _STATUSES for status in statuses)
        ):
            raise ValueError("invalid webhook configuration")
        endpoint = urlsplit(url)
        if (
            not endpoint.hostname
            or endpoint.username is not None
            or endpoint.port == 0
            or endpoint.netloc.endswith(":")
            or "%" in endpoint.netloc
            or endpoint.scheme not in ("https", "http")
            or (endpoint.scheme == "http" and not ip_address(endpoint.hostname).is_loopback)
        ):
            raise ValueError("invalid webhook URL")
        key = Path(secret_file)
        check_input(key, database)
        secret = read_secret(key)
        if len(secret) < 32:
            raise ValueError("short webhook secret")
        return cls(endpoint, secret.encode(), timeout, frozenset(statuses))

    def send(self, event_id: str, data: bytes) -> bool:
        event = json.loads(data)
        if not isinstance(event, dict) or event.get("status") not in _STATUSES:
            raise ValueError("invalid event status")
        if event["status"] not in self.statuses:
            return False
        headers = {
            "Content-Type": "application/json",
            "Idempotency-Key": event_id,
            "X-Hub-Signature-256": "sha256=" + hmac.digest(self.secret, data, "sha256").hex(),
        }
        client = HTTPSConnection if self.url.scheme == "https" else HTTPConnection
        target = self.url.path or "/"
        if self.url.query:
            target += "?" + self.url.query
        try:
            with closing(client(self.url.netloc, timeout=self.timeout)) as conn:
                conn.response_class = _Acknowledgment
                conn.request("POST", target, data, headers)
                with conn.getresponse() as response:
                    if (
                        200 <= response.status < 300
                        and not response.headers.defects
                        and len(response.read(65537)) <= 65536
                        and not response.length
                    ):
                        return True
        except OSError, HTTPException, ValueError:
            # Protocol errors can contain arbitrary receiver data.
            pass
        raise OSError("webhook delivery failed")
