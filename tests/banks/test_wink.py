from email.message import EmailMessage
from hashlib import sha256

import pytest

from bancartero.__main__ import parse

SUBJECT = "Transferencia recibida 23/04/2026 - 12:09 AM"
REF = "0000000000000000000000042"
BODY = f"""Transferencia recibida
¡Hola Winker!
Recibiste una transferencia SINPE a tu cuenta de ahorros Wink.
Estos son los detalles de la transacción:
*Monto recibido:* 4,321.09 colones
*Cuenta de destino:* Cuenta de ahorros en colones
*Número de comprobante:* {REF}
*Fecha y hora de la transferencia:* 23/04/2026, 12:09 AM (hora de Costa Rica)"""


def html(body: str) -> str:
    return "<p>" + body.replace("*", "").replace("\n", "</p><p>") + "</p>"


def notice(body: str, subject: str = SUBJECT, alternative: str | None = None) -> bytes:
    msg = EmailMessage()
    msg["From"] = "transacciones@holawink.com"
    msg["Subject"] = subject
    msg.set_content(body)
    if alternative:
        msg.add_alternative(html(alternative), subtype="html")
    return msg.as_bytes()


@pytest.mark.parametrize(("unit", "currency"), [("colones", "CRC"), ("dólares", "USD")])
def test_received(unit: str, currency: str) -> None:
    body = BODY.replace("colones", unit)
    raw = notice(body, alternative=body)
    [event] = parse(raw)
    assert event == {
        "schema_version": 1,
        "event_id": sha256(raw + b"\0" + b"0").hexdigest(),
        "trust": "unverified",
        "bank": "Wink",
        "template": "wink.sinpe_received.v1",
        "status": "parsed",
        "kind": "transfer",
        "direction": "credit",
        "currency": currency,
        "amount": "4321.09",
        "amount_raw": "4,321.09",
        "reference": REF,
        "local_time": "2026-04-23T00:09",
    }


FOOTER = """*Importante:* Este mensaje se genera de forma automática, por favor no respondás a este correo.
Atentamente, *El equipo de WINK*
¿Te llegó este correo por error?
Podés reportarlo con servicio al cliente a soporte@holawink.com
Sos parte de la familia WINK. Si necesitás contactarnos haz *click aquí* y tendrás acceso a nuestros canales de atención."""


@pytest.mark.parametrize(
    ("token", "amount"),
    [("4,321", "4321.00"), ("4\u202f321,9", "4321.90"), ("9" * 15, "9" * 15 + ".00")],
)
def test_received_amount(token: str, amount: str) -> None:
    [row] = parse(notice(BODY.replace("4,321.09", token)))
    assert row["amount_raw"] == token and row["amount"] == amount


def test_footer_and_pm() -> None:
    body = (BODY + "\n" + FOOTER).replace("12:09 AM", "03:09 PM")
    [event] = parse(notice(body, SUBJECT.replace("12:09 AM", "03:09 PM"), body))
    assert event["local_time"] == "2026-04-23T15:09"


@pytest.mark.parametrize(
    "body",
    [
        BODY.replace("4,321.09 colones", "4,321.09"),
        BODY.replace("4,321.09", "4.321"),
        BODY.replace("4,321.09", "9" * 16 + ".00"),
        BODY.replace("4,321.09", "0.00"),
        BODY.replace("4,321.09", "43,21.09"),
        BODY.replace("colones", "dólares", 1),
        BODY.replace(REF, REF[:-1]),
        BODY.replace(REF, REF + "1"),
        BODY.replace("23/04", "31/04"),
        BODY.replace("12:09 AM", ""),
        BODY + "\nMonto recibido: 1.00 colones",
        BODY + "\n" + FOOTER + "\nTransferencia reversada",
    ],
)
def test_unsafe_receipt(body: str) -> None:
    [event] = parse(notice(body))
    assert event["status"] == "needs_review"
    assert "amount" not in event


def test_routing_and_conflicts() -> None:
    assert parse(notice(BODY).replace(b"holawink.com", b"example.invalid")) == []
    assert parse(notice(BODY, "Re: " + SUBJECT))[0]["reason"] == "unknown_template"
    wrong = SUBJECT.replace("AM", "PM")
    assert parse(notice(BODY, wrong))[0]["reason"] == "conflicting_headers"
    [event] = parse(notice(BODY, alternative=BODY.replace("4,321", "1,234")))
    assert event["reason"] == "conflicting_bodies"


@pytest.mark.parametrize(
    ("subject", "body", "template", "reason"),
    [
        (
            "Notificación de envío 23/04/2026 - 15:00",
            (
                "Tu transferencia de SINPE móvil fue procesada correctamente.\n"
                "*Monto transferido:* 23.00 colones\n*Fecha de la transferencia:* 23/04/2026"
            ),
            "wink.sinpe_sent.v1",
            "missing_time",
        ),
        (
            "Notificación de transacción en TIENDA FICTICIA CR 23/04/2026 - 12:09 AM",
            "Se registró una transacción con tu tarjeta.\n*Monto de la compra:* 12.00",
            "wink.card.v1",
            "missing_currency",
        ),
        (
            "Pago de tarjeta de crédito exitoso",
            (
                "¡Pago de tarjeta de crédito exitoso!\nTarjeta de crédito: XXXX XXXX XXXX 2345\n"
                "Monto: ₡12.00"
            ),
            "wink.payment.v1",
            "missing_time",
        ),
    ],
)
def test_review_only(subject: str, body: str, template: str, reason: str) -> None:
    [event] = parse(notice(body, subject, body))
    assert event["template"] == template
    assert event["status"] == "needs_review"
    assert event["reason"] == reason
    assert not {"direction", "amount", "currency", "local_time"} & event.keys()
    assert parse(notice(BODY, subject))[0]["reason"] == "unknown_template"
