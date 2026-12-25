import hashlib
import json
from functools import partial
from pathlib import Path

import pytest
from jsonschema import Draft202012Validator

from bancartero.banks import popular
from bancartero.banks.bac import BANK
from bancartero.events import events as emit
from bancartero.schema import schema as event_schema

events = partial(emit, bank=BANK, template=BANK.templates[0])

ROW = {
    "status": "parsed",
    "currency": "CRC",
    "amount": "12450.00",
    "amount_raw": "12,450.00",
    "merchant": "Example Market",
    "instrument_last4": "0000",
    "reference": "00012345",
    "occurred_at": "2026-10-14T17:22:00-06:00",
}


@pytest.mark.parametrize(
    ("shape", "width", "seconds"),
    [
        ("card_seconds_ref12", 12, True),
        ("card_minutes_ref12", 12, False),
        ("account_seconds_ref25", 25, True),
        ("mobile_transfer", 25, True),
        ("mobile_minutes", 25, False),
        ("account_minutes", 25, False),
    ],
)
def test_reference_and_time_precision(shape: str, width: int, seconds: bool) -> None:
    validator = Draft202012Validator(
        {"$defs": event_schema()["$defs"], "$ref": "#/$defs/" + shape}
    )
    minute = "2026-01-15T10:30"
    row = {"reference": "0" * width, "local_time": minute + (":15" if seconds else "")}
    if shape.startswith("card"):
        row.update(merchant="Example", instrument_last4="0000")
    if shape.startswith("account"):
        assert not validator.is_valid(row)
        row.update(account_last4="0000")
    validator.validate(row)
    assert not validator.is_valid({**row, "reference": "1" * (width - 1)})
    assert not validator.is_valid({**row, "local_time": minute if seconds else minute + ":15"})


def test_merchant_without_card_number() -> None:
    v = Draft202012Validator(
        {"$defs": event_schema()["$defs"], "$ref": "#/$defs/merchant_seconds"}
    )
    row = {"merchant": "Demo", "local_time": "2025-01-01T00:00:00", "currency": "CRC"}
    v.validate(row)
    for invalid in (
        {"merchant": ""},
        {"local_time": "2025-01-01T00:00"},
        {"currency": "USD"},
        {"reference": "123"},
    ):
        assert not v.is_valid({**row, **invalid})


def test_popular_mobile_requires_crc() -> None:
    row = {
        "status": "parsed",
        "currency": "CRC",
        "amount": "125.00",
        "amount_raw": "125",
        "reference": "0" * 25,
        "local_time": "2026-01-15T10:30:15",
    }
    (event,) = emit(b"msg", [[row]], bank=popular.BANK, template=popular.mobile.TEMPLATE)
    validator = Draft202012Validator(event_schema())
    validator.validate(event)
    assert not validator.is_valid({**event, "currency": "USD"})


@pytest.mark.parametrize("value", ["0" * 13, "X" * 201])
def test_transfer_text_output_limits(value: str) -> None:
    # Exercise the output boundary directly, not a new bank layout.
    row = {"status": "parsed", "_source_name": value, "_concept": value}
    (event,) = emit(b"msg", [[row]], bank=popular.BANK, template=popular.mobile.TEMPLATE)
    assert "source" not in event and "concept" not in event


def test_envelope_and_contract() -> None:
    raw = Path("tests/fixtures/bac/purchase.mime").read_bytes()
    (event,) = events(raw, [[ROW]])
    assert event == {
        **ROW,
        "event_id": hashlib.sha256(raw + b"\0" + b"0").hexdigest(),
        "schema_version": 1,
        "bank": "BAC",
        "kind": "card_purchase",
        "direction": "debit",
        "trust": "unverified",
        "template": "bac.card.v1",
    }
    schema = json.loads(Path("schema/event-v1.json").read_text())
    Draft202012Validator.check_schema(schema)
    validator = Draft202012Validator(schema)
    validator.validate(event)
    validator.validate(event | {"amount_raw": "12 450,00"})
    assert not validator.is_valid({k: v for k, v in event.items() if k != "amount_raw"})
    for bad in (
        {"amount_raw": "12  450"},
        {"amount_raw": "1 234\xa0567"},
        {"amount": "12450.00\n"},
        {"amount_raw": "0.00"},
        {"amount_raw": "USD 12450"},
        {"amount": 0.1},
        {"amount": "0.00"},
        {"currency": None},
        {"instrument_last4": "12345"},
        {"trust": "verified"},
        {"amount": "10.245"},
        {"raw": "secret"},
        {"status": "ignored"},
    ):
        assert not validator.is_valid({**event, **bad})


@pytest.mark.parametrize(
    ("alternatives", "status", "reason"),
    [
        ([[ROW], [dict(ROW, amount="15.00")]], "needs_review", "conflicting_bodies"),
        ([[ROW], [ROW, ROW]], "needs_review", "conflicting_bodies"),
        ([[]], "needs_review", "unknown_template"),
        ([[{"status": "ignored", "reason": "declined"}]], "ignored", "declined"),
        (
            [[{"status": "needs_review", "reason": "invalid_amount"}]],
            "needs_review",
            "invalid_amount",
        ),
    ],
)
def test_nonbookable(
    alternatives: list[list[dict[str, str]]], status: str, reason: str
) -> None:
    (event,) = events(b"msg", alternatives)
    validator = Draft202012Validator(json.loads(Path("schema/event-v1.json").read_text()))
    validator.validate(event)
    assert event["status"] == status and event["reason"] == reason
    assert not {"amount", "direction", "merchant", "kind"}.intersection(event)
    assert not validator.is_valid({**event, "amount": "12.00"})


def test_conflict_only_affects_disputed_position() -> None:
    rows = [ROW, ROW, ROW]
    first, disputed, last = events(b"msg", [rows, [ROW, dict(ROW, amount="15.00"), ROW]])
    expected = events(b"msg", [rows])
    assert first == expected[0] and last == expected[2]
    assert disputed["event_id"] == expected[1]["event_id"]
    assert disputed["status"] == "needs_review" and disputed["reason"] == "conflicting_bodies"
    assert "amount" not in disputed


def test_all_rows_once_distinct_and_replayable() -> None:
    rows = [{"status": "ignored", "reason": "declined"}, ROW, ROW]
    result = events(b"msg", [rows, rows])
    assert result == events(b"msg", [rows])
    assert [r["status"] for r in result] == ["ignored", "parsed", "parsed"]
    assert len({str(r["event_id"]) for r in result}) == 3
