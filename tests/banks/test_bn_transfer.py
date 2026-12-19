from email.message import EmailMessage

import pytest
from jsonschema import Draft202012Validator

from bancartero.__main__ import parse
from bancartero.events import Event
from bancartero.schema import schema

DIGITAL = "bncontactodigital@bncr.fi.cr"
CONTACT = "bncontacto@bncr.fi.cr"
DATED = "Comprobante de Transacción 30/07/2025 14:04:39"
STATIC = "BNCR – Comprobante de transacción"
LEGACY_SUBJECT = "Comprobante de Transacción 7/30/2025 02:04:39 PM"
BODY = """Estimado(a): CLIENTE EJEMPLO:
El Banco Nacional le informa que PERSONA PRUEBA realizó una transferencia electrónica a su cuenta N°000-00-000-000123-4
La transferencia se realizó el día 30/07/2025 a las 14:04:39 horas; por un monto de 12500.50 Colones, por concepto de Prueba 2.
El número de comprobante es 00001234 Muchas gracias."""
OTHER = (
    BODY.replace("EJEMPLO:", "EJEMPLO .")
    .replace("-4\n", "-4.\n")
    .replace("1234 Muchas", "1234. Muchas")
)
LEGACY = (
    BODY.replace(
        "Estimado(a): CLIENTE EJEMPLO:",
        "¡Usted ha recibido una transferencia! Estimado(a) Cliente: :",
    ).replace("le informa", "le comunica")
    + " Usted puede verificar su transacción en el estado de cuenta de BN Internet Banking o BN Móvil Descargue ya la aplicación BN Más Cerca de Usted Todos los Derechos Reservados No imprima este comprobante si no es necesario, salvemos árboles."
)
DTR = "Transferencia SINPE DTR procesada satisfactoriamente"


def event(
    body: str = BODY, subject: str = DATED, sender: str = DIGITAL, html: str | None = None
) -> Event:
    msg = EmailMessage()
    msg["From"] = sender
    msg["Subject"] = subject
    msg.set_content(body)
    if html is not None:
        msg.add_alternative(f"<p>{html}</p>", subtype="html")
    [row] = parse(msg.as_bytes())
    Draft202012Validator(schema()).validate(row)
    return row


@pytest.mark.parametrize(
    ("text", "subject", "sender"),
    [
        (BODY, DATED, DIGITAL),
        (OTHER, STATIC, CONTACT),
        (LEGACY, LEGACY_SUBJECT, DIGITAL),
    ],
)
def test_credit(text: str, subject: str, sender: str) -> None:
    row = event(text, subject, sender, text)
    assert row.pop("event_id")
    assert row == {
        "bank": "Banco Nacional",
        "template": "bn.transfer.v1",
        "schema_version": 1,
        "trust": "unverified",
        "status": "parsed",
        "kind": "transfer",
        "direction": "credit",
        "currency": "CRC",
        "amount": "12500.50",
        "amount_raw": "12500.50",
        "local_time": "2025-07-30T14:04:39",
        "account_last4": "1234",
        "source": {"name": "PERSONA PRUEBA"},
        "destination": {"account_last4": "1234"},
        "concept": "Prueba 2",
        "reference": "00001234",
    }


@pytest.mark.parametrize("token", ["12\u202f500,5", "12.500,50", "12 500.50"])
def test_credit_amount(token: str) -> None:
    row = event(BODY.replace("12500.50", token))
    assert row["amount_raw"] == token and row["amount"] == "12500.50"


def test_padded_subject() -> None:
    assert event(subject=DATED.replace(" 30/", "  30/"))["status"] == "parsed"


@pytest.mark.parametrize("memo", ["Transferencia Ejemplo", "Transferencia ABC"])
def test_transfer_memo(memo: str) -> None:
    assert event(BODY.replace("Prueba 2", memo))["status"] == "parsed"


@pytest.mark.parametrize(
    "memo",
    [
        "Transferencia rechazada",
        "Transferencia pendiente",
        "Transferencia revertida",
        "Transferencia fallida",
        "Transferencia futura",
        "Transferencia 500",
        "Transferencia a otra cuenta",
        "Transferencia denegada",
        "Se acreditará después",
        "No aprobada",
        "NoProcesada",
        "Transferencia suspendida",
    ],
)
def test_contradictions(memo: str) -> None:
    assert event(BODY.replace("Prueba 2", memo))["status"] == "needs_review"


def test_unverified_currency_is_not_a_credit() -> None:
    row = event(BODY.replace("Colones", "Dólares"))
    assert row["status"] == "needs_review" and "amount" not in row


@pytest.mark.parametrize(
    ("source", "change"),
    [
        ("a su cuenta", "desde su cuenta"),
        ("realizó una", "programó una"),
        ("realizó una", "no realizó una"),
        ("realizó una", "jamás realizó una"),
        ("realizó una", "jamas realizó una"),
        ("realizó una", "JAMÁS realizó una"),
        ("realizó una", "tampoco realizó una"),
        ("realizó una", "Tampoco realizó una"),
        ("Prueba 2", "Se aplicará mañana"),
        ("Prueba 2", "Transferencia rechazada"),
        ("Prueba 2", "Monto: USD 2.00"),
        ("Prueba 2", "Reversada"),
        ("Prueba 2", "Otro 500.00"),
        ("Prueba 2", "Pendiente"),
        ("Prueba 2", "DEVUELTA"),
        ("12500.50", "12,500"),
        ("12500.50", "1234567890123"),
        ("12500.50", "0.00"),
        ("12500.50", "-1.00"),
        ("12500.50", "1,25.00"),
        ("Colones", "Euros"),
        ("-000123-4", "-123-4"),
        ("00001234", ""),
        ("30/07", "31/02"),
        ("14:04:39", "24:04:39"),
        ("14:04:39", "14:04"),
        ("gracias.", "gracias. Anulada"),
    ],
)
def test_unsafe(source: str, change: str) -> None:
    row = event(BODY.replace(source, change))
    assert row["status"] == "needs_review" and "amount" not in row


@pytest.mark.parametrize(
    ("body", "subject", "sender"),
    [
        (BODY, DATED, CONTACT),
        (BODY, STATIC, DIGITAL),
        (OTHER, STATIC, DIGITAL),
        (OTHER, DATED, CONTACT),
        (LEGACY, LEGACY_SUBJECT, CONTACT),
        (LEGACY, DATED, DIGITAL),
        (LEGACY, LEGACY_SUBJECT.replace("7/30", "30/7"), DIGITAL),
        (LEGACY, LEGACY_SUBJECT.replace("PM", "AM"), DIGITAL),
        (BODY, DATED.replace("30/07", "29/07"), DIGITAL),
        (BODY, DATED.replace("14:", "13:"), DIGITAL),
        (BODY, "Re: " + DATED, DIGITAL),
        (BODY, "Voucher Digital", DIGITAL),
    ],
)
def test_wrong_header(body: str, subject: str, sender: str) -> None:
    assert event(body, subject, sender)["status"] == "needs_review"


def test_conflict() -> None:
    for change in ["000-01-000-000123-4", "111-00-000-000123-4"]:
        assert (
            event(html=BODY.replace("000-00-000-000123-4", change))["reason"]
            == "conflicting_bodies"
        )
    assert event(BODY + BODY)["status"] == "needs_review"


def test_dtr_no_guessed_debit() -> None:
    row = event(
        "El Banco Nacional le informa que la transferencia SINPE DTR realizada a la cuenta de prueba fue procesada de forma satisfactoria.",
        DTR,
        CONTACT,
    )
    assert row["reason"] == "unclear_direction" and "amount" not in row
