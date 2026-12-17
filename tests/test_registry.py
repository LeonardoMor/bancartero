import json
import subprocess
import sys
from dataclasses import replace
from email.message import EmailMessage
from pathlib import Path

import pytest
from jsonschema import Draft202012Validator

from bancartero import banks
from bancartero.__main__ import parse
from bancartero.banks.bac import BANK
from bancartero.banks.promerica import BANK as OTHER


def cli(command: str) -> str:
    return subprocess.check_output(
        [sys.executable, "-B", "-m", "bancartero", command],
        env={"PYTHONPATH": "src"},
        text=True,
    )


def test_supported_banks() -> None:
    listing = cli("banks")
    assert "BAC" in listing and "Promerica" in listing
    for bank in banks.discover():
        assert Path(
            "src/bancartero/banks", bank.templates[0].id.split(".")[0], "__init__.py"
        ).is_file()
        assert bank.name in listing
        for template in bank.templates:
            assert template.id in listing


@pytest.mark.parametrize(
    "bad",
    [
        replace(BANK, templates=BANK.templates * 2),
        replace(BANK, templates=()),
        replace(BANK, templates=(replace(BANK.templates[0], direction="from_row"),)),
        replace(BANK, templates=(replace(BANK.templates[0], senders=OTHER.senders),)),
        replace(BANK, templates=(replace(BANK.templates[0], kind=""),)),
        replace(BANK, templates=(replace(BANK.templates[0], direction=""),)),
        replace(BANK, senders=frozenset()),
        replace(BANK, name=OTHER.name),
        replace(BANK, domains=frozenset({"*.baccredomatic.cr"})),
        replace(BANK, domains=frozenset({"unrelated.invalid"})),
        replace(BANK, senders=BANK.senders | {"other@promerica.fi.cr"}),
        replace(BANK, senders=BANK.senders | {"other@promerica.fi.cr"}, domains=OTHER.domains),
        replace(BANK, senders=OTHER.senders),
        replace(BANK, templates=OTHER.templates),
        replace(BANK, templates=(replace(BANK.templates[0], id="bac.card"),)),
    ],
)
def test_invalid_registration(monkeypatch: pytest.MonkeyPatch, bad: banks.Bank) -> None:
    monkeypatch.setattr("bancartero.banks.bac.BANK", bad)
    with pytest.raises(ValueError):
        banks.discover()


@pytest.fixture
def demo(monkeypatch: pytest.MonkeyPatch) -> banks.Bank:
    monkeypatch.setattr(banks, "__path__", [*banks.__path__, str(Path("examples").resolve())])
    return next(bank for bank in banks.discover() if bank.name == "Demo")


FIRST = b"Purchase 2026-01-01T12:00-06:00 Market ****1234 USD 12.34"
SECOND = b"2026-01-01T12:00|0000000123|1234|Market|CRC 12.34"


def message(body: bytes) -> bytes:
    return b"From: notify@demo.invalid\nSubject: Purchase\n\n" + body


@pytest.mark.parametrize(
    ("body", "identity"), [(FIRST, "demo.purchase.v1"), (SECOND, "demo.receipt.v1")]
)
def test_demo(demo: banks.Bank, body: bytes, identity: str) -> None:
    [event] = parse(message(body))
    assert event["template"] == identity and event["bank"] == demo.name
    assert event["amount"] == event["amount_raw"] == "12.34" and event["trust"] == "unverified"
    [whole] = parse(message(body.replace(b"12.34", b"1 234")))
    assert whole["amount"] == "1234.00" and whole["amount_raw"] == "1 234"


def test_ambiguous(demo: banks.Bank, monkeypatch: pytest.MonkeyPatch) -> None:
    first, second = demo.templates
    duplicate = replace(second, parse=first.parse)
    monkeypatch.setattr(
        "bancartero.banks.demo.BANK", replace(demo, templates=(first, duplicate))
    )
    [event] = parse(message(FIRST))
    assert event["reason"] == "ambiguous_template" and "amount" not in event


def test_domain_only_identifies_bank(demo: banks.Bank) -> None:
    raw = message(FIRST).replace(b"notify@demo.invalid", b"other@DEMO.INVALID")
    [row] = parse(raw)
    assert row["bank"] == demo.name and row["reason"] == "unknown_sender"
    assert row["status"] == "needs_review" and row["trust"] == "unverified"
    assert "amount" not in row
    for domain in (b"sub.demo.invalid", b"demo.invalid.evil", b"notdemo.invalid"):
        assert parse(raw.replace(b"DEMO.INVALID", domain)) == []


def test_schema_drift() -> None:
    assert cli("schema") == Path("schema/event-v1.json").read_text()


def test_generated_contract(demo: banks.Bank) -> None:
    from bancartero.schema import schema

    contract = schema()
    Draft202012Validator.check_schema(contract)
    validator = Draft202012Validator(contract)
    for body in (FIRST, SECOND):
        [item] = parse(message(body))
        validator.validate(item)
        assert not validator.is_valid(item | {"bank": "BAC"})
        assert not validator.is_valid(item | {"template": demo.review_id})
    [unknown] = parse(message(b"unrecognized"))
    validator.validate(unknown)
    assert unknown["reason"] == "unknown_template" and unknown["template"] == demo.review_id
    assert not validator.is_valid(unknown | {"status": "ignored"})
    msg = EmailMessage()
    msg["From"] = "notify@demo.invalid"
    msg["Subject"] = "Purchase"
    msg.set_content(FIRST.decode())
    msg.add_alternative(SECOND.decode(), subtype="html")
    [conflict] = parse(msg.as_bytes())
    validator.validate(conflict)
    assert conflict["status"] == "needs_review" and "amount" not in conflict


def test_promerica_review_and_card_cannot_ignore() -> None:
    [review] = parse(b"From: info@promerica.fi.cr\n\nunknown")
    validator = Draft202012Validator(json.loads(cli("schema")))
    assert review["template"] == "promerica.review.v1"
    for template in ("promerica.review.v1", "promerica.card.v1"):
        candidate = review | {"template": template}
        validator.validate(candidate)
        assert not validator.is_valid(candidate | {"status": "ignored"})


@pytest.mark.parametrize("body", [FIRST, SECOND])
def test_demo_invalid_fields(demo: banks.Bank, body: bytes) -> None:
    for old, new, reason in [
        (b"12.34", b"0.00", "invalid_amount"),
        (b"01-01", b"02-30", "invalid_date"),
    ]:
        [event] = parse(message(body.replace(old, new)))
        assert event["reason"] == reason and "amount" not in event
