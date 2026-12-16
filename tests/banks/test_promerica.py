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
    message["Subject"] = "Tu transacción fue procesada ¡Revisá tu comprobante!"
    message.set_content(html, subtype="html", cte="base64")
    return message


@pytest.mark.parametrize(
    "token",
    ["123456", "123,456", "123 456", "123\xa0456", "123\u202f456", "123.456,00", "123456.0"],
)
def test_amount_formats(token: str) -> None:
    from bancartero.parser import parse

    [row] = parse(receipt(HTML.replace("123,456.78", token)).as_bytes())
    assert row["amount"] == "123456.00" and row["amount_raw"] == token
    SCHEMA.validate(row)


def test_equivalent_amount_alternatives() -> None:
    from bancartero.parser import parse

    msg = receipt(HTML)
    msg.add_alternative(HTML.replace("123,456.78", "123 456,78"), subtype="html")
    [row] = parse(msg.as_bytes())
    assert row["amount_raw"] == "123,456.78" and row["amount"] == "123456.78"


def test_exact_receipt_is_an_outgoing_purchase() -> None:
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
        "status": "parsed",
        "kind": "card_purchase",
        "direction": "debit",
        "amount": "123456.78",
        "amount_raw": "123,456.78",
        "currency": "CRC",
        "instrument_last4": "0000",
        "merchant": "Mercado Ejemplo",
        "reference": "0000000002",
        "local_time": "2024-02-29T00:07",
    }
    for change in (
        {"direction": "credit"},
        {"status": "needs_review"},
        {"currency": "USD"},
        {"kind": "transfer"},
        {"occurred_at": "2024-02-29T00:07-06:00"},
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
        ("CRC: 123,456.78", "CRC: 123  456"),
        ("CRC: 123,456.78", "CRC: 123<br>456"),
        ("CRC: 123,456.78", "CRC: 123<br>,45"),
        ("CRC: 123,456.78", "CRC: 123<br>.45"),
        ("CRC: 123,456.78", "CRC: 123\t456"),
        ("CRC: 123,456.78", "CRC: 123\n456"),
        ("456.78</p>", "456.78</p><p>-JPY 1&nbsp;000</p>"),
        ("CRC: 123,456.78", "CRC: 123.456"),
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
        ("Te compartimos el detalle:", "Detalle de movimiento"),
        ("<table>", "<p>Otra operación</p><table>"),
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
        "Reembolso",
        "Reversión",
        "Devolución",
        "Aviso de ingreso",
        "Movimiento de entrada",
        "Movimiento entrante",
        "Dinero recibido",
        "Una devolución",
        "Abono a su tarjeta",
        "Crédito recibido",
        "Nota de crédito",
        "Transferencia",
        "Retiro",
        "Reintegro",
        "Pendiente",
        "Monto acreditado",
        "Tipo de transacción: Crédito",
        "Tipo de movimiento: Crédito",
        "Tipo de movimiento: Ingreso",
        "Campo desconocido: Otro",
        "Tel: 25000000 | Operación: Otra",
        "Aviso de CREDITO a su tarjeta de crédito",
        "Crédito",
        "Estado: En revisión",
        "Dirección: entrada",
        "Pago de tarjeta",
        "Monto: 800",
        "Transacción: ingreso",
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


@pytest.mark.parametrize(
    "subject",
    [None, "Aviso de crédito", "Re: Tu transacción fue procesada ¡Revisá tu comprobante!"],
)
def test_wrong_subject_is_not_a_purchase(subject: str | None) -> None:
    from bancartero.__main__ import parse

    msg = receipt(HTML)
    del msg["Subject"]
    if subject is not None:
        msg["Subject"] = subject
    [item] = parse(msg.as_bytes())
    SCHEMA.validate(item)
    assert item["status"] == "needs_review" and "direction" not in item and "amount" not in item


def test_footer_is_not_another_amount() -> None:
    from bancartero.__main__ import parse

    footer = "<p>Si no realizó esta transacción, llame al Tel: 2500-0000 o Fax 2500-0001.</p>"
    footer += "<p>feb 2024</p><p>Tel: 25000000</p><p>Fax: 2500-0001</p>"
    footer += "<p>Descargá nuestra nueva App: Promerica Móvil</p>"
    [item] = parse(receipt(HTML + footer).as_bytes())
    assert item["amount"] == "123456.78"


@pytest.mark.parametrize(
    "cards",
    [
        "tarjeta de débito y crédito",
        "tarjetas de débito y crédito",
        "tarjeta de débito o crédito",
        "tarjeta de crédito",
    ],
)
def test_generic_card_footer_is_not_a_credit(cards: str) -> None:
    from bancartero.__main__ import parse

    [item] = parse(receipt(HTML + f"<p>Consultas sobre {cards}.</p>").as_bytes())
    assert item["direction"] == "debit"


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
