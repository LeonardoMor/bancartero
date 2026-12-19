# Fictional reconstruction of Movo's BN fixtures; see THIRD_PARTY_NOTICES.
from email.message import EmailMessage

import pytest
from jsonschema import Draft202012Validator

from bancartero.__main__ import parse
from bancartero.events import Event
from bancartero.schema import schema

VOUCHER = """Estimado señor(a): PERSONA EJEMPLO
Reciba un cordial saludo de parte del Banco Nacional.
Por este medio le hacemos llegar el comprobante de Compra realizada en MERCADO EJEMPLO CRI el 6 de Setiembre de 2025 a las 12:09 a.m.
MERCADO EJEMPLO CRI
Sep 6, 2025 - 12:09 a.m.
MASTERCARD ************0042
NRO. AUT: 000001
REF: 00000002
TOTAL: CRC 3500,00
Estimado cliente, esta notificación es generada de forma automática de acuerdo con lo establecido por el Banco Central de Costa Rica, en su Reglamento del Sistema de Tarjetas de Pago, por lo que agradecemos no responder este correo."""
HELP = """Con el fin de brindarle una mejor atención, le solicitamos que las consultas referentes a tarjetas de crédito y débito sean dirigidas a nuestro CENTRO ESPECIALIZADO DE TARJETAS, al teléfono 0000-0000 opción 1-1. Para consultas relacionadas con cualquier otro servicio del Banco Nacional, por favor, contacte a nuestro CENTRO DE LLAMADAS, al teléfono 0000-0000. Muchas gracias"""


def voucher(text: str, html: str | None = None, subject: str = "Voucher Digital") -> Event:
    msg = EmailMessage()
    msg["From"] = "BN Contacto Digital <bncontacto@bncr.fi.cr>"
    msg["Subject"] = subject
    msg.set_content(text)
    if html is not None:
        msg.add_alternative(f"<p>{html}</p>", subtype="html")
    [row] = parse(msg.as_bytes())
    Draft202012Validator(schema()).validate(row)
    return row


def test_card_purchase_scheduled_payments_descriptor() -> None:
    merchant = "EJEMPLO -PAGOS PROGRAMADOS CIUDAD"
    body = (
        VOUCHER.replace("MERCADO EJEMPLO CRI", merchant + " CR")
        .replace("Compra realizada", "COMPRA realizada")
        .replace("6 de Setiembre", "18 de Diciembre")
        .replace("Sep 6", "Dic 18")
        .replace("12:09 a.m.", "03:15")
        .replace("00000002", "000000000042")
        + " "
        + HELP
        + "."
    )
    plain = (
        body.replace("PERSONA EJEMPLO", "*PERSONA EJEMPLO*")
        .replace("COMPRA", "*COMPRA*")
        .replace(merchant + " CR", f"*{merchant} CR*", 1)
        .replace("18 de Diciembre de 2025", "*18 de Diciembre de 2025*")
        .replace("03:15", "*03:15*", 1)
    )
    row = voucher(plain, body)
    assert row["status"] == "parsed" and row["direction"] == "debit"
    assert row["merchant"] == merchant and row["reference"] == "000000000042"
    assert row["local_time"] == "2025-12-18T03:15" and row["amount"] == "3500.00"
    assert voucher(plain, body.replace("000001", "000002"))["reason"] == "conflicting_bodies"

    # Separate vouchers can describe two actual charges of the same amount.
    second = voucher(
        plain.replace("000000000042", "000000000043"),
        body.replace("000000000042", "000000000043"),
    )
    assert second["direction"] == "debit" and second["amount"] == row["amount"]
    assert second["reference"] != row["reference"] and second["event_id"] != row["event_id"]


def test_purchase() -> None:
    compact = (
        VOUCHER.replace("Compra realizada", "Comprarealizada")
        .replace("2025 a", "2025a")
        .replace("MASTERCARD ", "MASTERCARD")
    )
    row = voucher(compact, VOUCHER + " " + HELP)
    assert row.pop("event_id")
    assert row == {
        "schema_version": 1,
        "bank": "Banco Nacional",
        "template": "bn.voucher.v1",
        "trust": "unverified",
        "kind": "card_purchase",
        "direction": "debit",
        "status": "parsed",
        "merchant": "MERCADO EJEMPLO",
        "instrument_last4": "0042",
        "reference": "00000002",
        "currency": "CRC",
        "amount": "3500.00",
        "amount_raw": "3500,00",
        "local_time": "2025-09-06T00:09",
    }


@pytest.mark.parametrize(
    ("src", "dst"),
    [
        ("Compra", "Devolución"),
        ("Compra", "Compra rechazada"),
        ("Compra", "Retiro"),
        ("Compra", "Compra pendiente"),
        ("PERSONA", "DENEGADA"),
        ("Sep 6", "Oct 6"),
        ("Sep 6", "Sep 7"),
        ("12:09", "01:09"),
        ("12:09", "13:09"),
        ("MERCADO", "OTRO"),
        ("************0042", "0000000000000042"),
        ("CRC", "$"),
        ("CRC", "EUR"),
        ("3500,00", "0,00"),
        ("3500,00", "3,500"),
        ("3500,00", "3.500"),
        ("3500,00", "1234567890123"),
        ("3500,00", "3500,00 TOTAL: CRC 20,00"),
        ("000001", ""),
        ("00000002", "--"),
        ("correo.", "correo. Anulada"),
    ],
)
def test_bad_voucher(src: str, dst: str) -> None:
    row = voucher(VOUCHER.replace(src, dst, 1))
    assert row["status"] == "needs_review" and "amount" not in row


@pytest.mark.parametrize(
    "text",
    [
        VOUCHER + VOUCHER,
        VOUCHER.replace("MERCADO", "RECHAZADO"),
        VOUCHER.replace("MERCADO", "CLIENTE@EXAMPLE.INVALID"),
        VOUCHER.replace("12:09", "00:09"),
        VOUCHER.replace("6 de", "31 de").replace("Sep 6", "Sep 31"),
    ],
)
def test_conflicts(text: str) -> None:
    assert voucher(text)["status"] == "needs_review"


@pytest.mark.parametrize("token", ["3500", "3\xa0500", "3.500,0"])
def test_voucher_amount(token: str) -> None:
    row = voucher(VOUCHER.replace("3500,00", token))
    assert row["amount_raw"] == token and row["amount"] == "3500.00"


def test_currency_and_noon() -> None:
    row = voucher(VOUCHER.replace("a.m.", "p.m.").replace("CRC 3500,00", "USD 1,234.56"))
    assert (
        row["currency"] == "USD"
        and row["amount"] == "1234.56"
        and row["local_time"] == "2025-09-06T12:09"
    )


@pytest.mark.parametrize(
    "status",
    [
        "COMPRA DEVUELTA",
        "CompraDevuelta",
        "COMPRARECHAZADA",
        "TransacciónDenegada",
        "CompraNoAprobada",
        "CompraNoAutorizada",
        "CompraPendiente",
        "CompraReversada",
        "Devuelto",
        "Revertida",
        "Extornada",
        "Reintegrada",
        "Declinada",
        "Denegado",
    ],
)
@pytest.mark.parametrize("field", ["PERSONA EJEMPLO", "MERCADO EJEMPLO"])
def test_contradictory_status(field: str, status: str) -> None:
    row = voucher(VOUCHER.replace(field, f"{field} {status}"))
    assert row["status"] == "needs_review" and "amount" not in row


def test_headers_and_mime() -> None:
    assert voucher(VOUCHER, subject="Re: Voucher Digital")["status"] == "needs_review"
    assert (
        voucher(VOUCHER, VOUCHER.replace("000001", "000002"))["reason"] == "conflicting_bodies"
    )
    assert (
        voucher(VOUCHER, VOUCHER.replace("3500,00", "3501,00"))["reason"]
        == "conflicting_bodies"
    )
