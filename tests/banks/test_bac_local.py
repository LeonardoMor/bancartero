from email.message import EmailMessage

import pytest
from jsonschema import Draft202012Validator

from bancartero.__main__ import parse
from bancartero.events import Event
from bancartero.schema import schema

NOTICE = """BAC Credomatic le comunica que PERSONA DE EJEMPLO realizó una transferencia
electrónica a su cuenta N° *****0042.
La transferencia se realizó el día 29-02-2024 a las 09:31:00 horas;
por un monto de 5.000,00 CRC, por concepto de: prueba.
El número de referencia es 0000001234"""


@pytest.mark.parametrize(
    ("amount", "expected"), [("5.000,00", "5000.00"), ("5", "5.00"), ("5\xa0000,5", "5000.50")]
)
def test_destination_credit(amount: str, expected: str) -> None:
    from bancartero.banks.bac.local import parse_local

    [event] = parse_local(NOTICE.replace("5.000,00", amount))
    assert event["status"] == "parsed"
    assert event["direction"] == "credit"
    assert event["local_time"] == "2024-02-29T09:31:00"
    assert event["account_last4"] == "0042"
    assert event["amount_raw"] == amount and event["currency"] == "CRC"
    assert event["amount"] == expected
    assert event["reference"] == "0000001234"
    assert "*****" not in str(event)


@pytest.mark.parametrize(
    "body",
    [
        NOTICE + NOTICE,
        NOTICE.replace("prueba", "otro 2 000"),
        NOTICE + " Reversada",
        NOTICE.replace("5.000,00", "0,00"),
        NOTICE.replace("5.000,00", "5,000"),
        NOTICE.replace("2024", "2023"),
        NOTICE.replace("CRC", ""),
        NOTICE.replace("a su", "desde su"),
        NOTICE.replace("prueba", "otro monto de 25,00 CRC"),
        NOTICE.replace("*****", "12345"),
        NOTICE.replace("realizó", "no realizó"),
    ],
)
def test_unsafe(body: str) -> None:
    from bancartero.banks.bac.local import parse_local

    assert not any(row["status"] == "parsed" for row in parse_local(body))


SUBJECT = "Notificación de transferencia de: PERSONA EJEMPLO"
FULL = (
    "Notificación de Transferencia Local " * 2
    + "Estimado(a) CLIENTE EJEMPLO: "
    + NOTICE.replace("N° *****", "N°" + "*" * 18).replace("5.000,00", "5,000.00")
    + " Muchas Gracias. Este mensaje es generado por un sistema automático, agradecemos no responder a su dirección. Si necesita ayuda por favor dirija su consulta a Servicio al Cliente al teléfono 0000-0000. Nota Importante: Para recibir un comprobante con validez legal solicítelo en cualquiera de nuestras sucursales. Enviado desde Banca en Línea Descarga nuestras apps 2024 © BAC International Bank. Todos los derechos reservados."
)


def notice(body: str, subject: str = SUBJECT) -> list[Event]:
    msg = EmailMessage()
    msg["From"] = "notificaciones@baccredomatic.com"
    msg["Subject"] = subject
    msg.set_content(body)
    return parse(msg.as_bytes())


def test_local_contract() -> None:
    [item] = notice(FULL)
    validator = Draft202012Validator(schema())
    validator.validate(item)
    assert not validator.is_valid(item | {"direction": "debit"})
    assert not validator.is_valid(item | {"counterparty_account_last4": "1234"})
    assert not validator.is_valid(item | {"local_time": "2024-02-29T09:31"})
    del item["local_time"]
    assert not validator.is_valid(item)
    assert not validator.is_valid(item | {"occurred_at": "2024-02-29T09:31:00-06:00"})


def test_local_notice() -> None:
    [item] = notice(FULL)
    assert item["direction"] == "credit" and item["amount"] == "5000.00"
    assert item["template"] == "bac.local.v1" and item["kind"] == "transfer"
    assert "_evidence" not in item and "CLIENTE EJEMPLO" not in str(item)
    assert item["source"] == {"name": "PERSONA DE EJEMPLO"}
    assert item["destination"] == {"account_last4": "0042"}
    assert item["concept"] == "prueba."


@pytest.mark.parametrize(
    "body,subject",
    [
        (FULL, "Otro"),
        (FULL, SUBJECT + " RECHAZADA"),
        (FULL, SUBJECT + " PROGRAMADA"),
        (FULL + " Anulada", SUBJECT),
        (FULL.replace("prueba", "debitado"), SUBJECT),
        (FULL.replace("prueba", "8.00"), SUBJECT),
    ],
)
def test_review_local(body: str, subject: str) -> None:
    [item] = notice(body, subject)
    assert item["status"] == "needs_review" and "direction" not in item


def test_memo_can_echo_the_same_currency_only() -> None:
    for memo, status in [
        ("Pago CRC", "parsed"),
        ("Pago colones", "parsed"),
        ("Pago USD", "needs_review"),
        ("Pago 10 CRC", "needs_review"),
    ]:
        [item] = notice(FULL.replace("prueba.", memo))
        assert item["status"] == status


def test_future_sinpe_notice_is_not_local_credit() -> None:
    body = (
        "Notificación de Transferencia SINPE " * 2 + "Estimado(a) Cliente: EJEMPLO : "
        "BAC Credomatic le comunica que EJEMPLO realizó una transferencia SINPE a su cuenta N°0000. "
        "El número de referencia es 000000000 y se aplicará en su cuenta mañana."
    )
    [item] = notice(body)
    assert item["status"] == "needs_review" and "amount" not in item


@pytest.mark.parametrize(
    "word",
    [
        "Se aplicará mañana.",
        "Se aplicará en breve.",
        "Pago futuro",
        "Diferida",
        "Será procesada el próximo día hábil.",
        "Será aplicada el próximo día hábil.",
        "Serán procesadas.",
        "Sera procesado.",
        "Seran aplicados.",
        "Próximo día hábil.",
        "Siguiente dia habil.",
        "Por aplicar.",
        "Por procesar.",
        "Se va a aplicar.",
        "Pendiente.",
        "En proceso.",
        "Se procesarán.",
        "Reembolso",
        "Revertida",
        "Negada",
        "Falló",
        "Devuelta",
        "SINPE",
        "Declinada",
        "No autorizada",
        "100 colones",
        "USD 10",
        "100 EUR",
        "estado: rechazado",
    ],
)
def test_extra_evidence(word: str) -> None:
    [item] = notice(FULL.replace("prueba.", word))
    assert item["status"] == "needs_review" and "amount" not in item


@pytest.mark.parametrize("memo", ["Pago dolares", "Pago dólares", "Pago USD"])
def test_dollar_memo(memo: str) -> None:
    [item] = notice(FULL.replace("CRC", "USD").replace("prueba.", memo))
    assert item["status"] == "parsed" and item["currency"] == "USD"
