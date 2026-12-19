from email.message import EmailMessage

import pytest
from jsonschema import Draft202012Validator

from bancartero.__main__ import parse
from bancartero.events import Event
from bancartero.schema import schema

PAYMENT = """Comprobante de pago de tarjeta BAC Comprobante de pago de tarjeta
Tarjeta de crédito Número: 0000-00**-****-0000 Nombre: CLIENTE / EJEMPLO
Monto del pago: 100,000.00 CRC Cuenta origen Número: *****1111 Nombre: PERSONA EJEMPLO
Monto del débito: 100,000.00 CRC Tipo de cambio: 1.00 Referencia: 0012
Fecha de pago: 2026/01/02 14:30:02"""
CASH = """Aviso: Retiro sin tarjeta exitoso Estimado(a) CLIENTE EJEMPLO:
BAC le informa se retiró éxitosamente dinero sin tarjeta para el código que usted creó
con las siguientes características: Monto: 10,000.00 CRC
Fecha y hora en qué se retiró el dinero: 12/01/2026 12:34:56
Descripción del código creado: Retiro sin tarjeta
Lugar donde se retiró el dinero: EJEMPLO - ATM 1 Muchas gracias."""


def receipt(sender: str, subject: str, body: str) -> Event:
    msg = EmailMessage()
    msg["From"] = sender + "@baccredomatic.com"
    msg["Subject"] = subject
    msg.set_content(body)
    [result] = parse(msg.as_bytes())
    Draft202012Validator(schema()).validate(result)
    return result


CREATION = """Aviso: Creación retiro sin tarjeta Estimado(a) CLIENTE:
BAC le informa que creó un código que puede ser utilizado para retirar dinero sin tarjeta.
El código tiene las siguientes características: Monto: 10,000.00 CRC
Validez: Para ser retirado el 1/02/2026 * Descripción del código creado: Retiro sin tarjeta"""


@pytest.mark.parametrize(
    ("sender", "subject", "text", "old", "new", "status"),
    [
        ("comprobante", "Notificación de pago", PAYMENT, "0000-00**", "1234-56**", "parsed"),
        ("alerta", "Retiro sin tarjeta retirado", CASH, "ATM 1", "ATM 2", "parsed"),
        (
            "alerta",
            "Creación de retiro sin tarjeta",
            CREATION,
            "10,000.00",
            "20,000.00",
            "ignored",
        ),
    ],
)
def test_alternatives(
    sender: str, subject: str, text: str, old: str, new: str, status: str
) -> None:
    for html, expected in [(text, status), (text.replace(old, new), "needs_review")]:
        msg = EmailMessage()
        msg["From"] = sender + "@baccredomatic.com"
        msg["Subject"] = subject
        msg.set_content(text)
        msg.add_alternative(f"<p>{html}</p>", subtype="html")
        [row] = parse(msg.as_bytes())
        Draft202012Validator(schema()).validate(row)
        assert "_evidence" not in row and row["status"] == expected
        if expected == "needs_review":
            assert row["reason"] == "conflicting_bodies" and "amount" not in row


def test_payment_legs() -> None:
    row = receipt("comprobante", "Notificación de pago", PAYMENT)
    assert row["kind"] == "card_payment" and row["direction"] == "debit"
    assert row["account_last4"] == "1111" and row["instrument_last4"] == "0000"
    assert row["reference"] == "0012" and row["local_time"] == "2026-01-02T14:30:02"
    assert not Draft202012Validator(schema()).is_valid(
        {k: v for k, v in row.items() if k != "instrument_last4"}
    )


def test_cash_has_no_routing_identifier() -> None:
    row = receipt("alerta", "Retiro sin tarjeta retirado", CASH)
    assert row["kind"] == "cash_withdrawal" and row["direction"] == "debit"
    assert row["local_time"] == "2026-01-12T12:34:56"
    for key in ("reference", "account_last4", "instrument_last4"):
        assert not Draft202012Validator(schema()).is_valid(row | {key: "0000"})


@pytest.mark.parametrize(
    ("sender", "subject", "text"),
    [
        ("comprobante", "Retiro sin tarjeta retirado", CASH),
        ("notificacion", "Notificación de pago", PAYMENT),
        ("alerta", "Creación de retiro sin tarjeta", CASH),
        ("comprobante", "Otra cosa", PAYMENT),
    ],
)
def test_misrouted_notice(sender: str, subject: str, text: str) -> None:
    row = receipt(sender, subject, text)
    assert row["status"] == "needs_review" and "amount" not in row
