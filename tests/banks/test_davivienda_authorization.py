"""Fictional reconstruction of a Davivienda authorization."""

import pytest
from test_davivienda import CARD, DEBIT, TRANSFER, event

SENDER = "costarica_clientes@davivienda.cr"
SUBJECT = "Davivienda Autorizaciones"
BODY = (
    "Crédito Hipotecario Davivienda Davivienda S.A. : Estimado cliente: "
    "Davivienda le informa de la transacción realizada en: EXAMPLE MARKET CR, "
    "el 16/05/2026, a las 12:34, con la tarjeta DAVIVIENDA VISA DORA terminada en *0000, "
    "Autorización #000001, Ref#000000000001, en Colones por 1250.00 "
    "Para mayor información puede ingresar a Banca en Línea www.davivienda.cr "
    "Para mayor información puede ingresar a nuestra Banca en Línea"
)
NOTICE = (SUBJECT, BODY + " -" * 34)


@pytest.mark.parametrize("raw", ["1250.00", "1,250.00", "1,250", "1250", "1.250,00"])
def test_authorization(raw: str) -> None:
    body = BODY.replace("1250.00", raw)
    assert event((SUBJECT, body + " -" * 34), sender=SENDER, html=body + " - - -") == {
        "bank": "Davivienda",
        "schema_version": 1,
        "trust": "unverified",
        "template": "davivienda.authorization.v1",
        "kind": "card_purchase",
        "direction": "debit",
        "status": "parsed",
        "merchant": "EXAMPLE MARKET CR",
        "local_time": "2026-05-16T12:34",
        "instrument_last4": "0000",
        "reference": "000000000001",
        "amount": "1250.00",
        "amount_raw": raw,
        "currency": "CRC",
    }


def test_sender_and_subject_are_exclusive() -> None:
    assert event(NOTICE)["reason"] == "unknown_template"
    for case in (CARD, DEBIT, TRANSFER, ("Re: " + SUBJECT, NOTICE[1])):
        assert event(case, sender=SENDER)["reason"] == "unknown_template"


@pytest.mark.parametrize(
    "old,new",
    [
        ("EXAMPLE", "CompraReversada"),
        ("EXAMPLE", "RECHAZADA"),
        ("EXAMPLE", "DEVOLUCIÓN"),
        ("EXAMPLE", "AUTORIZACIÓN 1234567"),
        ("EXAMPLE", "VOID"),
        ("EXAMPLE", "CASHBACK"),
        ("EXAMPLE", "RETIRO"),
        ("EXAMPLE MARKET CR", "EXAMPLE MARKET CR "),
        ("EXAMPLE", "Ref1234567890123"),
        ("EXAMPLE", "USD 12.00"),
        ("16/05", "31/02"),
        ("12:34", "24:00"),
        ("*0000", "0000"),
        ("VISA DORA", "VISA"),
        ("#000001, Ref", "000001, Ref"),
        ("Ref#000000000001", "Ref000000000001"),
        ("Ref#000000000001", "Ref00000000000001"),
        ("Colones", "Dólares"),
        ("1250.00", "0.00"),
        ("1250.00", "1.250"),
        ("1250.00", "1,250.001"),
        ("1250.00", "1,234,567,890,123"),
        ("1250.00", "1250.001"),
        ("1250.00", "1250.00 en Colones por 1.00"),
        ("www.davivienda.cr", ""),
        (NOTICE[1], NOTICE[1] * 2),
        (NOTICE[1], NOTICE[1] + " Anulada"),
    ],
)
def test_unsafe_notice(old: str, new: str) -> None:
    assert old in NOTICE[1]
    row = event((SUBJECT, NOTICE[1].replace(old, new)), sender=SENDER)
    assert row["status"] == "needs_review" and "amount" not in row


def test_private_authorization_conflict() -> None:
    other = NOTICE[1].replace("Autorización #000001", "Autorización #000002")
    assert event(NOTICE, sender=SENDER, html=other)["reason"] == "conflicting_bodies"


@pytest.mark.parametrize(
    "descriptor", ["Xx.X/X X", "X*X +0000", "EXAMPLE * ABCDEFGHIJ 555-010-1234 GB"]
)
def test_dollar_authorization(descriptor: str) -> None:
    text = NOTICE[1].replace("Colones", "Dolares US").replace("EXAMPLE MARKET CR", descriptor)
    row = event((SUBJECT, text), sender=SENDER)
    assert row["status"] == "parsed" and row["currency"] == "USD"
    assert row["amount"] == "1250.00" and row["merchant"] == descriptor
    assert row["local_time"] == "2026-05-16T12:34" and row["instrument_last4"] == "0000"
