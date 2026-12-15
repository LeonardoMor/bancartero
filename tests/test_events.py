import hashlib
import json
from functools import partial
from pathlib import Path

import pytest
from jsonschema import Draft202012Validator

from bancartero.banks.bac import BANK
from bancartero.events import events as emit

events = partial(emit, bank=BANK, template=BANK.templates[0])

ROW = {
    "status": "parsed",
    "currency": "CRC",
    "amount": "12450.00",
    "merchant": "Example Market",
    "instrument_last4": "0000",
    "reference": "00012345",
    "occurred_at": "2026-10-14T17:22:00-06:00",
}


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
    for bad in (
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
    assert len({r["event_id"] for r in result}) == 3
