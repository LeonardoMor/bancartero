import json
from email.message import EmailMessage
from pathlib import Path

import pytest
from jsonschema import Draft202012Validator

HTML = Path("tests/fixtures/promerica/card.html").read_text()
SCHEMA = Draft202012Validator(json.loads(Path("schema/event-v1.json").read_text()))


def receipt(html: str) -> EmailMessage:
    message = EmailMessage()
    message["From"] = "Banco Promerica <info@promerica.fi.cr>"
    message["Subject"] = "Comprobante de ejemplo"
    message.set_content(html, subtype="html", cte="base64")
    return message


def test_receipt_does_not_establish_direction() -> None:
    from bancartero.__main__ import parse

    raw = receipt(HTML).as_bytes()
    [event] = parse(raw)
    SCHEMA.validate(event)
    assert parse(raw) == [event]
    assert event == {
        "event_id": event["event_id"],
        "schema_version": 1,
        "trust": "unverified",
        "bank": "Promerica",
        "template": "promerica.card.v1",
        "status": "needs_review",
        "reason": "unknown_direction",
        "amount": "123456.78",
        "currency": "CRC",
        "instrument_last4": "0000",
        "merchant": "Mercado Ejemplo",
        "reference": "0000000002",
        "local_time": "2024-02-29T00:07",
    }
    for change in (
        {"direction": "debit"},
        {"status": "parsed"},
        {"bank": "BAC"},
        {"amount": "0.00"},
        {"reason": "unknown_template"},
    ):
        assert not SCHEMA.is_valid(event | change)


@pytest.mark.parametrize(
    ("old", "new"),
    [
        ("000001", "DENEGADA"),
        ("000001", ""),
        ("0000000002", "0000000002222222"),
        ("****-****-****-0000", "4000-0000-0000-0000"),
        ("0000</td>", "12345</td>"),
        ("CRC: 123,456.78", "CRC: 0.00"),
        ("CRC: 123,456.78", "CRC: 001.00"),
        ("CRC: 123,456.78", "USD: 123,456.78"),
        ("CRC: 123,456.78", "123,456.78"),
        ("CRC: 123,456.78", "CRC: 123,456.789"),
        ("2024", "2025"),
        ("00:07", "24:00"),
        ("con éxito", "rechazada"),
        ("Mercado Ejemplo", "4000 0000 0000 0000"),
        ("Mercado Ejemplo", "example@example.invalid"),
        ("Mercado Ejemplo", "REVERSo"),
        ("<table>", "<p>ANULADA</p><table>"),
        ("Monto", "Saldo"),
        ("456.78</p>", "456.78</p><p>CRC: 222.00</p>"),
        ("456.78</p>", "456.78</p><p>USD: 8.00</p>"),
        ("</p>\n<table>", "</p><p>Monto</p><table>"),
    ],
)
def test_unsupported_layout_has_no_receipt_fields(old: str, new: str) -> None:
    from bancartero.__main__ import parse

    assert old in HTML
    [item] = parse(receipt(HTML.replace(old, new)).as_bytes())
    SCHEMA.validate(item)
    assert item["status"] == "needs_review" and "amount" not in item and "merchant" not in item


@pytest.mark.parametrize(
    "extra",
    [
        "USD 8.00",
        "8.00 USD",
        "8.00",
        "1.234,56",
        "crc 800",
        "800 CRC",
        "EUR: 8.00",
        "MXN 1,000.00",
        "MXN: 800",
        "800 MXN",
        "cad : - 800",
        "+ 800 : GBP",
        "-JPY 1,000",
        "$8.00",
        "₡: 800",
        "800₡",
        "8,00 €",
        "€ 8,00",
        "Transacción no fue autorizada",
        "NO APROBADA",
        "Pago no fue realizado",
        "Transacción no se realizó",
        "Operación no se pudo procesar",
        "Transacción fallida",
        "Compra cancelada",
        "Pago negado",
        "Transacción sin éxito",
    ],
)
def test_conflicting_evidence_suppresses_receipt(extra: str) -> None:
    from bancartero.__main__ import parse

    [item] = parse(receipt(HTML + f"<p>{extra}</p>").as_bytes())
    SCHEMA.validate(item)
    assert item["status"] == "needs_review"
    fields = {"amount", "currency", "merchant", "reference", "instrument_last4", "local_time"}
    assert fields.isdisjoint(item)


def test_footer_is_not_another_amount() -> None:
    from bancartero.__main__ import parse

    footer = "<p>Si no realizó esta transacción, llame al Tel: 2500-0000 o Fax 2500-0001.</p>"
    footer += "<p>feb 2024</p><p>Tel: 25000000</p><p>Fax: 2500-0001</p>"
    [item] = parse(receipt(HTML + footer).as_bytes())
    assert item["amount"] == "123456.78"


def test_multiple_receipts_are_ambiguous() -> None:
    from bancartero.__main__ import parse

    [item] = parse(receipt(HTML + HTML).as_bytes())
    assert item["status"] == "needs_review" and "amount" not in item


@pytest.mark.parametrize(
    ("old", "new"),
    [
        ("456.78", "456.79"),
        ("000001", "000003"),
        ("Ciudad Ejemplo/CR", "Otra Ciudad/CR"),
        (">Ejemplo</td>", ">Otro</td>"),
    ],
)
def test_disagreement_and_routing(old: str, new: str) -> None:
    from bancartero.__main__ import parse

    msg = receipt(HTML)
    msg.add_alternative(HTML.replace(old, new), subtype="html")
    [item] = parse(msg.as_bytes())
    SCHEMA.validate(item)
    assert item["reason"] == "conflicting_bodies" and "amount" not in item
    msg.replace_header("From", "info@example.invalid")
    assert parse(msg.as_bytes()) == []
