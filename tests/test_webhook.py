import hmac
import json
import runpy
import sys
from collections.abc import Iterator
from email.message import Message
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path
from threading import Thread

import pytest

from bancartero.webhook import Webhook

type Receiver = tuple[str, list[tuple[str, Message, bytes]]]

SECRET = "synthetic-key-01" * 2
EVENT_ID = "a" * 64
DATA = f'{{"status": "parsed", "event_id": "{EVENT_ID}"}}\n'.encode()


def config(tmp_path: Path, url: str, extra: str = "") -> Path:
    secret = tmp_path / "secret"
    secret.write_text(SECRET + "\n")
    secret.chmod(0o600)
    path = tmp_path / "webhook.toml"
    path.write_text(f'url="{url}"\nsecret_file="{secret}"\n{extra}')
    return path


@pytest.fixture
def receiver() -> Iterator[Receiver]:
    requests: list[tuple[str, Message, bytes]] = []

    class Handler(BaseHTTPRequestHandler):
        def do_POST(self) -> None:
            body = self.rfile.read(int(self.headers["Content-Length"]))
            requests.append((self.path, self.headers, body))
            if self.path in ("/keep", "/keep-body"):
                self.close_connection = False
                if self.path == "/keep":
                    self.wfile.write(b"HTTP/1.1 204 OK\r\n\r\n")
                else:
                    self.wfile.write(b"HTTP/1.1 200 OK\r\nContent-Length: 2\r\n\r\nok")
                return
            incomplete = {
                "/status": b"HTTP/1.1 200",
                "/truncated": b"HTTP/1.1 204 OK\r\nX-Test: partial",
                "/short": b"HTTP/1.1 200 OK\r\nContent-Length: 10\r\n\r\nabc",
            }
            if self.path in incomplete:
                self.wfile.write(incomplete[self.path])
                return
            if self.path == "/malformed":
                self.wfile.write(b"private reply\r\n")
                return
            if self.path == "/disconnect":
                return
            status = {"/redirect": 307, "/reject": 401, "/unavailable": 503}.get(self.path, 204)
            self.send_response_only(status, "private reply")
            if status == 307:
                self.send_header("Location", "/other")
            self.end_headers()

    with HTTPServer(("127.0.0.1", 0), Handler) as server:
        thread = Thread(target=server.serve_forever, args=(0.01,))
        thread.start()
        try:
            yield f"http://127.0.0.1:{server.server_port}", requests
        finally:
            server.shutdown()
            thread.join()


def test_example_receiver(tmp_path: Path, receiver: Receiver) -> None:
    receive = runpy.run_path("examples/webhook/receive.py")["receive"]
    url, requests = receiver
    body = Path("examples/purchase.json").read_bytes()
    event = json.loads(body)
    hook = Webhook.load(config(tmp_path, url), tmp_path / "events.sqlite")
    assert hook.send(event["event_id"], body)
    [(_, headers, raw)] = requests
    assert receive(raw, headers, SECRET.encode()) == event
    with pytest.raises(ValueError, match="signature"):
        receive(raw.rstrip(), headers, SECRET.encode())
    headers.replace_header("Idempotency-Key", EVENT_ID)
    with pytest.raises(ValueError, match="event"):
        receive(raw, headers, SECRET.encode())


def test_signed_post(
    tmp_path: Path,
    receiver: Receiver,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("http_proxy", "http://127.0.0.1:1")
    monkeypatch.setenv("no_proxy", "")
    url, requests = receiver
    target = "/private?key=example"
    hook = Webhook.load(config(tmp_path, url + target), tmp_path / "events.sqlite")
    assert hook.timeout == 10
    assert SECRET not in repr(hook) and target not in repr(hook)
    assert hook.send(EVENT_ID, DATA) is True
    signature = "sha256=" + hmac.digest(SECRET.encode(), DATA, "sha256").hex()
    [(path, headers, body)] = requests
    assert path == target and body == DATA
    assert headers["Content-Type"] == "application/json"
    assert headers["Idempotency-Key"] == EVENT_ID
    assert headers["X-Hub-Signature-256"] == signature


@pytest.mark.parametrize(
    "path",
    [
        "/redirect",
        "/reject",
        "/unavailable",
        "/malformed",
        "/disconnect",
        "/status",
        "/truncated",
        "/short",
    ],
)
def test_delivery_failure(tmp_path: Path, receiver: Receiver, path: str) -> None:
    url, requests = receiver
    hook = Webhook.load(config(tmp_path, url + path), tmp_path / "db")
    with pytest.raises(OSError, match="^webhook delivery failed$"):
        hook.send(EVENT_ID, DATA)
    assert len(requests) == 1


def test_status_filter(tmp_path: Path, receiver: Receiver) -> None:
    url, requests = receiver
    path = config(tmp_path, url + "?test=1", 'statuses=["needs_review"]\ntimeout=2')
    hook = Webhook.load(path, tmp_path / "events.sqlite")
    assert hook.timeout == 2
    assert hook.send(EVENT_ID, DATA) is False
    for invalid in (b"{}", b'{"status":"unknown"}', b'{"status":false}'):
        with pytest.raises(ValueError):
            hook.send(EVENT_ID, invalid)
    assert not requests
    assert hook.send(EVENT_ID, DATA.replace(b"parsed", b"needs_review")) is True
    assert requests[0][0] == "/?test=1"


def test_cli_retries_same_event_then_finalizes_filter(
    tmp_path: Path,
    receiver: Receiver,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    from bancartero.__main__ import main
    from bancartero.store import Store

    url, requests = receiver
    db = tmp_path / "state" / "events.sqlite"
    with Store(db) as store:
        store.start("synthetic", 1, 0)
        store.commit(0, 1, "notice", [{"status": "parsed"}, {"status": "ignored"}])
    path = config(tmp_path, url + "/unavailable", 'statuses=["parsed"]')
    args = ["bancartero", "deliver", "--database", str(db), "--webhook", str(path)]
    monkeypatch.setattr(sys, "argv", args)
    assert main() == 1
    assert not capsys.readouterr().out
    config(tmp_path, url, 'statuses=["parsed"]')
    assert main() == 0
    assert json.loads(capsys.readouterr().out) == {"published": 1, "filtered": 1, "pending": 0}
    config(tmp_path, url)
    assert main() == 0
    assert json.loads(capsys.readouterr().out) == {"published": 0, "pending": 0}
    [(_, first, original), (_, retry, body)] = requests
    assert original == body
    assert first["Idempotency-Key"] == retry["Idempotency-Key"] == json.loads(body)["event_id"]


@pytest.mark.parametrize(
    "extra",
    [
        'secret="inline"',
        "timeout=true",
        "timeout=0",
        "timeout=1.5",
        'statuses="parsed"',
        "statuses=[]",
        'statuses=["parsed","unknown"]',
        "statuses=[[]]",
    ],
)
def test_bad_settings(tmp_path: Path, extra: str) -> None:
    with pytest.raises(ValueError):
        Webhook.load(config(tmp_path, "https://example.invalid", extra), tmp_path / "db")


@pytest.mark.parametrize(
    "url",
    [
        "http://localhost/",
        "http://127.0.0.1.example.invalid/",
        "http://127.1/",
        "http://[::2]/",
        "http://192.0.2.1/",
        "ftp://127.0.0.1/",
        "https:///missing",
        "https://user:pass@example.invalid/",
        "https://example.invalid:65536/",
        "https://example.invalid/#fragment",
        "https://example.invalid/bad path",
    ],
)
def test_invalid_url(tmp_path: Path, url: str) -> None:
    with pytest.raises(ValueError):
        Webhook.load(config(tmp_path, url), tmp_path / "db")


@pytest.mark.parametrize("url", ["https://example.invalid/hook", "http://[::1]:8080/"])
def test_defaults(tmp_path: Path, url: str) -> None:
    hook = Webhook.load(config(tmp_path, url), tmp_path / "db")
    assert hook.statuses == {"parsed", "ignored", "needs_review"}


@pytest.mark.parametrize("suffix", ["", "-wal", "-shm", "-journal"])
@pytest.mark.parametrize("source", ["webhook.toml", "secret"])
def test_database_alias(tmp_path: Path, suffix: str, source: str) -> None:
    path = config(tmp_path, "https://example.invalid")
    (tmp_path / f"db{suffix}").hardlink_to(tmp_path / source)
    with pytest.raises(ValueError):
        Webhook.load(path, tmp_path / "db")


def test_secret(tmp_path: Path) -> None:
    path = config(tmp_path, "https://example.invalid")
    secret = tmp_path / "secret"
    secret.chmod(0o644)
    with pytest.raises(ValueError):
        Webhook.load(path, tmp_path / "db")
    secret.chmod(0o600)
    secret.write_text(SECRET[:-1] + "\n")
    with pytest.raises(ValueError):
        Webhook.load(path, tmp_path / "db")


@pytest.mark.parametrize("path", ["/keep", "/keep-body"])
def test_keep_alive(tmp_path: Path, receiver: Receiver, path: str) -> None:
    url, _ = receiver
    target = Webhook.load(config(tmp_path, url + path, "timeout=1"), tmp_path / "db")
    assert target.send(EVENT_ID, DATA)
