import json
import os
import subprocess
import sys
from email.message import EmailMessage
from pathlib import Path

import pytest
from jsonschema import Draft202012Validator

FIXTURE = Path("tests/fixtures/bac/purchase.mime").read_bytes()
BODY = FIXTURE.split(b"\n\n", 1)[1].decode()
VALIDATOR = Draft202012Validator(json.loads(Path("schema/event-v1.json").read_text()))


def cli(raw: bytes) -> subprocess.CompletedProcess[bytes]:
    return subprocess.run(
        [sys.executable, "-B", "-m", "bancartero", "parse"],
        env={**os.environ, "PYTHONPATH": "src"},
        check=False,
        input=raw,
        capture_output=True,
        timeout=6,
    )


def records(raw: bytes) -> list[dict[str, object]]:
    proc = cli(raw)
    assert proc.returncode == 0, proc.stderr
    assert proc.stderr == b""
    result = [json.loads(line) for line in proc.stdout.splitlines()]
    for item in result:
        VALIDATOR.validate(item)
    return result


def test_offline_cli() -> None:
    (event,) = records(FIXTURE)
    assert event["trust"] == "unverified"
    assert event["amount"] == "12450.00" and event["amount_raw"] == "12,450.00"
    assert event["merchant"] == "Example Market"
    assert event["reference"] == "00012345"
    assert event["instrument_last4"] == "0000"
    assert event["occurred_at"] == "2026-10-14T17:22:00-06:00"
    assert records(FIXTURE) == [event]


@pytest.mark.parametrize("data", [b"", b"not valid email SECRET", b"x" * (1048576 + 1)])
def test_sanitized_failure(data: bytes) -> None:
    proc = cli(data)
    assert proc.returncode == 1 and not proc.stdout
    assert proc.stderr == b"bancartero: invalid or unsupported message\n"


def test_html_with_folded_sender() -> None:
    html = Path("tests/fixtures/bac/purchase.html").read_bytes()
    headers = FIXTURE.split(b"\n\n", 1)[0].replace(b"text/plain", b"text/html")
    headers = headers.replace(b"From: ", b"From: Example\n <").replace(b".cr\n", b".cr>\n")
    [event] = records(headers + b"\n\n" + html)
    [plain] = records(FIXTURE)
    assert event == plain | {"event_id": event["event_id"]}


def test_no_bank_guess_from_unrelated_sender() -> None:
    assert records(FIXTURE.replace(b"baccredomatic.cr", b"example.invalid")) == []


def test_alternatives_and_multiple_rows() -> None:
    msg = EmailMessage()
    msg["From"] = "NotificacionBAC@baccredomatic.cr"
    msg["Subject"] = "Notificación de Transacción"
    body = BODY.replace("COMPRA", "RECHAZADA") + BODY
    msg.set_content(body, cte="quoted-printable")
    msg.add_alternative(
        "<html><body>" + body.replace("\n", "<br>") + "</body></html>", subtype="html"
    )
    first, second = records(msg.as_bytes())
    assert (first["status"], second["status"]) == ("ignored", "parsed")
    assert first["event_id"] != second["event_id"]
