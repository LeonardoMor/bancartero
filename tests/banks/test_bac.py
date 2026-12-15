import re

import pytest

from bancartero.banks.bac.card import parse_cards

PURCHASE = """Comercio: Example Market
Ciudad y país: Alajuela, Costa Rica
Fecha: Oct 14, 2026, 17:22:00
AMEX: ***********0000
Autorización: 000001
Referencia: 00012345
Tipo de Transacción: COMPRA
Monto: CRC 12,450.00"""
EXPECTED = {
    "status": "parsed",
    "amount": "12450.00",
    "currency": "CRC",
    "merchant": "Example Market",
    "instrument_last4": "0000",
    "occurred_at": "2026-10-14T17:22:00-06:00",
    "reference": "00012345",
}


def test_purchase() -> None:
    assert parse_cards(PURCHASE) == [EXPECTED]
    assert parse_cards(PURCHASE.replace("Autorización: 000001\n", "")) == [EXPECTED]


def assert_review(text: str) -> None:
    [item] = parse_cards(text)
    assert item.keys() == {"status", "reason"}
    assert item["status"] == "needs_review"
    assert re.fullmatch("[a-z]+(_[a-z]+)*", item["reason"])


@pytest.mark.parametrize(
    ("money", "currency", "amount"),
    [
        ("USD 12.450,00", "USD", "12450.00"),
        ("₡0,01", "CRC", "0.01"),
        ("CRC 100", "CRC", "100.00"),
        ("USD 9007199254740993.1", "USD", "9007199254740993.10"),
    ],
)
def test_amount(money: str, currency: str, amount: str) -> None:
    assert parse_cards(PURCHASE.replace("CRC 12,450.00", money)) == [
        EXPECTED | {"currency": currency, "amount": amount}
    ]


@pytest.mark.parametrize(
    "money",
    [
        "12.00",
        "$12",
        "EUR 1",
        "CRC 0",
        "USD -1",
        "CRC 1,234",
        "USD 1.234",
        "CRC 12,45.00",
        "CRC 12.450.00",
        "USD 12,450.001",
        "USD 1e3",
        "CRC 1 USD 2",
    ],
)
def test_bad_amount(money: str) -> None:
    assert_review(PURCHASE.replace("CRC 12,450.00", money))


@pytest.mark.parametrize(
    ("date", "iso"),
    [
        ("1/1/2026 12:00 AM", "2026-01-01T00:00"),
        ("14/10/2026 5:22:01 p. m.", "2026-10-14T17:22:01"),
        ("Dic. 31, 2026, 12:01 PM", "2026-12-31T12:01"),
        ("Feb 29 2024 00:00", "2024-02-29T00:00"),
    ],
)
def test_date(date: str, iso: str) -> None:
    assert parse_cards(PURCHASE.replace("Oct 14, 2026, 17:22:00", date)) == [
        EXPECTED | {"occurred_at": iso + "-06:00"}
    ]


@pytest.mark.parametrize(
    "date",
    [
        "",
        "Oct 14, 2026",
        "Foo 14, 2026 12:00",
        "29/2/2025 00:00",
        "1/1/2026 13:00 PM",
        "1/1/2026 0:00 AM",
        "1/1/2026 24:00",
        "1/1/2026 23:59:60",
    ],
)
def test_bad_date(date: str) -> None:
    assert_review(PURCHASE.replace("Oct 14, 2026, 17:22:00", date))


def test_unrelated() -> None:
    assert parse_cards("Oferta de Comercio: Example Market\nMonto: CRC 1") == []


@pytest.mark.parametrize(
    "heading",
    ["Transacción RECHAZADA", "Denegada", "Reverso", "Anulación", "Devolución", "Reembolso"],
)
def test_negative_preamble(heading: str) -> None:
    assert_review(heading + "\n" + PURCHASE)


def test_negative_heading_between_blocks() -> None:
    first, second = parse_cards(PURCHASE + "\nTransacción RECHAZADA\n" + PURCHASE)
    assert first == EXPECTED
    assert second == {"status": "needs_review", "reason": "invalid_purchase"}


@pytest.mark.parametrize(
    "separator", [" RECHAZADA ", "\nReembolso\n", " Transacción RECHAZADA "]
)
def test_ambiguous_negative_between_blocks(separator: str) -> None:
    rows = parse_cards(PURCHASE + separator + PURCHASE)
    assert [row["status"] for row in rows] == ["needs_review", "needs_review"]


def test_decline_does_not_hide_next_heading() -> None:
    declined = PURCHASE.replace("COMPRA", "COMPRA DENEGADA")
    rows = parse_cards(declined + "\nTransacción RECHAZADA\n" + PURCHASE)
    assert [row["status"] for row in rows] == ["ignored", "needs_review"]


def test_labeled_decline_stays_local() -> None:
    declined = PURCHASE.replace("000001", "DENEGADA")
    first, second = parse_cards(declined + "\nEstado: RECHAZADA\n" + PURCHASE)
    assert first == {"status": "ignored", "reason": "declined"}
    assert second == EXPECTED


def test_repeated_blocks() -> None:
    second = PURCHASE.replace("Example Market", "Cafe").replace("Referencia: 00012345\n", "")
    other = EXPECTED | {"merchant": "Cafe"}
    del other["reference"]
    assert parse_cards(PURCHASE + second.replace("\n", "") + PURCHASE) == [
        EXPECTED,
        other,
        EXPECTED,
    ]


@pytest.mark.parametrize("label", ["Comercio", "Fecha", "Tipo de Transacción", "AMEX", "Monto"])
def test_required(label: str) -> None:
    assert_review(re.sub(rf"(?m)^{label}:.*", "", PURCHASE))


@pytest.mark.parametrize(
    "extra",
    [
        "Monto: USD 12.00",
        "VISA: ****1234",
        "Fecha: 2/2/2026 12:00",
        "Comercio: Someone Else",
        "Tipo de Transaccion: DEVOLUCION",
        "Referencia: 1234",
    ],
)
def test_conflict(extra: str) -> None:
    assert_review(PURCHASE + "\n" + extra)


@pytest.mark.parametrize(
    "kind",
    ["COMPRA DENEGADA", "COMPRA RECHAZADA", "COMPRA DECLINADA", "COMPRA\nEstado: NEGADA"],
)
def test_denied(kind: str) -> None:
    assert parse_cards(PURCHASE.replace("COMPRA", kind)) == [
        {"status": "ignored", "reason": "declined"}
    ]


@pytest.mark.parametrize(
    ("source", "value"),
    [
        ("COMPRA", ""),
        ("COMPRA", "DEVOLUCIÓN"),
        ("COMPRA", "COMPRA ANULADA"),
        ("COMPRA", "COMPRA\nEstado: PENDIENTE"),
        ("COMPRA", "COMPRA\nEstado:"),
        ("COMPRA", "COMPRA DENEGADA\nEstado: APROBADA"),
        ("000001", "DENEGADA"),
        ("000001", "12A345"),
        ("000001", ""),
        ("***********0000", ""),
        ("***********0000", "1234567890123456"),
        ("***********0000", "****12345"),
        ("Example Market", "Example Market NO AUTORIZADA"),
        ("Alajuela, Costa Rica", "Alajuela, Costa Rica\nReverso"),
        ("00012345", "REF-RECHAZADA"),
        ("Example Market", ""),
        ("Example Market", "1234.5678.9012.3456"),
        ("Example Market", "Shop 1234 5678 9012 3456"),
        ("00012345", "1234567890123456"),
        ("00012345", ""),
        ("00012345", "123\nEmail: hidden@example.invalid"),
    ],
)
def test_unsafe_or_invalid(source: str, value: str) -> None:
    assert_review(PURCHASE.replace(source, value))


def test_cell_whitespace() -> None:
    text = PURCHASE.replace(": ", ":\n\t").replace("AMEX:\n\t***********", "VISA:••••")
    assert parse_cards(text.replace("COMPRA", "com\u200bpra")) == [EXPECTED]


def test_ambiguous_merchant_is_local() -> None:
    items = parse_cards(PURCHASE + "\nComercio: Extra\n" + PURCHASE)
    assert [item["status"] for item in items] == ["needs_review", "parsed"]
