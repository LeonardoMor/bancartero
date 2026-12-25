import hashlib
import json
from email.message import EmailMessage
from pathlib import Path

import pytest
from jsonschema import Draft202012Validator

from bancartero.__main__ import parse

SCHEMA = Draft202012Validator(json.loads(Path("schema/event-v1.json").read_text()))
SUBJECT = "Notificación de Transferencia SINPE"
BODY = """Notificación de Transferencia SINPE
Hola CLIENTE DE PRUEBA :
BAC le comunica que la transferencia SINPE en tiempo real con el número de referencia 0000000000000000000000001, se acreditó en la cuenta IBAN CR00000000000000000000 por un monto de 10,000.00 Colones, por concepto de prueba SINPE.Día y hora 15/01/2026 02:31:22 p.m.
Muchas gracias.
Notas Importantes: ..."""


def notice(body: str, alternative: str | None = None, subject: str = SUBJECT) -> bytes:
    msg = EmailMessage()
    msg["From"] = "notificacionbac@baccredomatic.cr"
    msg["Subject"] = subject
    msg.set_content(body, cte="quoted-printable")
    if alternative is not None:
        msg.add_alternative(alternative.replace("\n", "<br>"), subtype="html", cte="base64")
    return msg.as_bytes()


@pytest.mark.parametrize("direction", ["credit", "debit"])
def test_transfer(direction: str) -> None:
    body = BODY if direction == "credit" else BODY.replace("acreditó en", "debitó de")
    raw = notice(body, body)
    [event] = parse(raw)
    assert event == {
        "schema_version": 1,
        "event_id": hashlib.sha256(raw + b"\x000").hexdigest(),
        "bank": "BAC",
        "template": "bac.sinpe.v1",
        "trust": "unverified",
        "status": "parsed",
        "kind": "transfer",
        "direction": direction,
        "amount": "10000.00",
        "amount_raw": "10,000.00",
        "currency": "CRC",
        "account_last4": "0000",
        ("destination" if direction == "credit" else "source"): {"account_last4": "0000"},
        "concept": "prueba SINPE.",
        "reference": "0000000000000000000000001",
        "occurred_at": "2026-01-15T14:31:22-06:00",
    }
    SCHEMA.validate(event)
    role = "destination" if direction == "credit" else "source"
    assert not SCHEMA.is_valid({k: v for k, v in event.items() if k != role})


def test_transfer_only_sender() -> None:
    sender = b"notificaciones@baccredomatic.cr"
    [transfer] = parse(notice(BODY).replace(b"notificacionbac@baccredomatic.cr", sender))
    assert transfer["kind"] == "transfer"
    purchase = Path("tests/fixtures/bac/purchase.mime").read_bytes()
    [review] = parse(purchase.replace(b"NotificacionBAC@baccredomatic.cr", sender))
    assert review["reason"] == "unknown_template"
    assert review["template"] == "bac.review.v1"
    assert not parse(notice(BODY).replace(b"baccredomatic.cr", b"example.invalid"))


def test_transfer_contract() -> None:
    [event] = parse(notice(BODY))
    assert not SCHEMA.is_valid(event | {"counterparty_account_last4": "1234"})
    SCHEMA.validate(
        event | {"counterparty_account_last4": "1234", "source": {"account_last4": "1234"}}
    )
    unstamped = event.copy()
    del unstamped["occurred_at"]
    assert not SCHEMA.is_valid(unstamped)
    assert not SCHEMA.is_valid(unstamped | {"local_time": "2026-01-15T14:31:22"})
    for bad in (
        {"direction": "from_row"},
        {"reference": "ref1234"},
        {"account_last4": "12345"},
        {"counterparty_account_last4": "123"},
        {"merchant": "Market"},
        {"instrument_last4": "1234"},
        {"local_time": "2026-01-15T14:31"},
    ):
        assert not SCHEMA.is_valid(event | bad)
    [card] = parse(Path("tests/fixtures/bac/purchase.mime").read_bytes())
    assert not SCHEMA.is_valid(card | {"direction": "credit"})
    assert not SCHEMA.is_valid(card | {"account_last4": "1234"})


@pytest.mark.parametrize(
    ("old", "new"),
    [
        ("Colones", ""),
        ("Colones", "Euros"),
        ("10,000.00", "0.00"),
        ("10,000.00", "10,000.001"),
        ("10,000.00", "-15"),
        ("15/01", "31/02"),
        ("02:31:22", "13:31:22"),
        ("acreditó en", "debitó en"),
        ("acreditó en", "procesó en"),
        ("acreditó en", "acredıtó en"),
        ("...", "Transferencia falló"),
        ("...", "FALLÓ"),
        ("...", "Rechazada por fondos insuficientes"),
        ("referencia 0", "referencia X"),
        ("IBAN CR0", "IBAN CR"),
        ("prueba SINPE", "prueba USD 1.00"),
        ("prueba SINPE", "Rechazada"),
        ("prueba SINPE", "Programada para mañana"),
        ("prueba SINPE", "Agendada"),
        ("prueba SINPE", "Será procesada el próximo día hábil"),
        ("prueba SINPE", "Será aplicada el próximo día hábil"),
        ("prueba SINPE", "Serán procesadas"),
        ("prueba SINPE", "Sera procesado"),
        ("prueba SINPE", "Seran aplicados"),
        ("prueba SINPE", "Próximo día hábil"),
        ("prueba SINPE", "Siguiente dia habil"),
        ("prueba SINPE", "Por aplicar"),
        ("prueba SINPE", "Por procesar"),
        ("prueba SINPE", "Se va a aplicar"),
        ("prueba SINPE", "Pendiente"),
        ("prueba SINPE", "En proceso"),
        ("prueba SINPE", "Se procesarán"),
        ("prueba SINPE", "Mañana"),
        ("prueba SINPE", "Se acreditará"),
        ("...", "Referencia: 5678"),
        ("...", "se debitó de la cuenta"),
        ("...", "Día y hora 16/01/2026 11:10:09 a.m."),
        ("...", "IBAN CR11000000000000000000"),
        ("...", "Monto: 200 Colones"),
        ("...", "EUR 5"),
        ("...", "REVERTIDA"),
        ("...", "NO SE ACREDITÓ"),
        ("...", "Pendiente"),
        ("...", BODY),
    ],
)
def test_reject_unsafe_transfer(old: str, new: str) -> None:
    [event] = parse(notice(BODY.replace(old, new)))
    assert event["status"] == "needs_review"
    SCHEMA.validate(event)


@pytest.mark.parametrize(
    ("old", "new"),
    [
        ("CR00", "CR10"),
        ("acreditó en", "debitó de"),
        ("prueba SINPE", "otro concepto"),
        ("CLIENTE", "OTRO"),
        ("10,000.00", "15.00"),
        ("Colones", "Dólares"),
        (BODY, "Sin detalles"),
    ],
)
def test_mime_disagreement(old: str, new: str) -> None:
    [event] = parse(notice(BODY, BODY.replace(old, new)))
    assert event.get("reason") == "conflicting_bodies"
    SCHEMA.validate(event)


def test_cross_template_conflict() -> None:
    card = Path("tests/fixtures/bac/purchase.mime").read_text().split("\n\n")[1]
    [event] = parse(notice(BODY, card))
    assert event["reason"] == "ambiguous_template"
    SCHEMA.validate(event)


FOOTER = """En caso de que reciba un reporte de una transacción que usted no efectuó, favor llamar inmediatamente al teléfono 0000-0000.
2030 © BAC International Bank. Todos los derechos reservados."""


@pytest.mark.parametrize("direction", ["credit", "debit"])
def test_standard_footer(direction: str) -> None:
    body = BODY if direction == "credit" else BODY.replace("acreditó en", "debitó de")
    [event] = parse(notice(body.replace("...", FOOTER), body.replace("...", FOOTER)))
    assert event["status"] == "parsed" and event["direction"] == direction
    SCHEMA.validate(event)


@pytest.mark.parametrize("extra", ["Monto: USD 5", "Rechazada", "Aviso no autorizado", "Otro"])
def test_unrecognized_footer(extra: str) -> None:
    for notes in (FOOTER + " " + extra, FOOTER.replace("0000-0000", extra)):
        [event] = parse(notice(BODY.replace("...", notes)))
        assert event["status"] == "needs_review"


HEADER = f"BAC San José {SUBJECT} {SUBJECT} Hola PERSONA EJEMPLO : "
MASKED = "CR0000XXXXXXXXXXXX0000"
REFERENCE = "0000000000000000000000001"
END = f" Muchas gracias. Notas Importantes: {FOOTER}"
CREDIT = HEADER + BODY.split("\n")[2].replace("CR00000000000000000000", MASKED) + END
DEBIT = (
    HEADER + "BAC le comunica que la transferencia SINPE en tiempo real con el número de "
    f"referencia {REFERENCE}, debitando su cuenta IBAN {MASKED} por un monto de 123.00 "
    "Dolares. Día y hora: 14/01/2026 09:01:02 a.m. fue aplicada correctamente." + END
)
RECEIVED = (
    HEADER.replace("Hola ", "Hola: ")
    + "BAC Credomatic le comunica que recibió una transferencia "
    f"SINPE con el número de referencia {REFERENCE} a su cuenta IBAN {MASKED} por un monto de "
    "123.00 Dólares por concepto DEMO-PAGO-PRUEBA, la cual se aplicó correctamente el día "
    "14/1/2026 a las 1:12 PM." + END
)


@pytest.mark.parametrize(
    ("body", "subject", "direction", "stamp"),
    [
        (CREDIT, SUBJECT, "credit", "2026-01-15T14:31:22"),
        (DEBIT, "Notificación de Transferencia", "debit", "2026-01-14T09:01:02"),
        (
            RECEIVED,
            "Notificación Transferencia SINPE Tiempo Real BAC SAN JOSE S.A",
            "credit",
            "2026-01-14T13:12",
        ),
    ],
)
def test_masked_notices(body: str, subject: str, direction: str, stamp: str) -> None:
    [event] = parse(notice(body, body, subject))
    assert event["status"] == "parsed"
    SCHEMA.validate(event)
    assert event["direction"] == direction and event["occurred_at"] == stamp + "-06:00"
    assert event["reference"] == REFERENCE and event["account_last4"] == "0000"
    assert (event["currency"], event["amount"]) == (
        ("CRC", "10000.00") if body == CREDIT else ("USD", "123.00")
    )


@pytest.mark.parametrize(
    "body",
    [
        DEBIT.replace("fue aplicada correctamente.", ""),
        DEBIT.replace("fue aplicada", "no fue aplicada"),
        DEBIT.replace(REFERENCE, REFERENCE[1:]),
        DEBIT.replace("Dolares", ""),
        DEBIT.replace("09:01:02", "09:01"),
        RECEIVED.replace("se aplicó correctamente", "no se aplicó correctamente"),
        RECEIVED.replace(
            "se aplicó correctamente",
            "se aplicó correctamente, la cual se aplicó correctamente",
        ),
        RECEIVED.replace("DEMO", "USD 1.00"),
        RECEIVED.replace("1:12 PM", "13:12 PM"),
        CREDIT.replace("X", "x"),
        CREDIT.replace("XX", "X", 1),
        CREDIT.replace("XX", "0X", 1),
    ],
)
def test_invalid_masked_notice(body: str) -> None:
    [event] = parse(notice(body))
    assert event["status"] == "needs_review"
    SCHEMA.validate(event)


def test_masked_conflict_and_subject_scope() -> None:
    [conflict] = parse(notice(DEBIT, DEBIT.replace("CR0000", "CR1000")))
    assert conflict["reason"] == "conflicting_bodies"
    [other] = parse(notice(RECEIVED, subject=SUBJECT + " pendiente"))
    assert other["reason"] == "unknown_template"
    local = "BAC Credomatic le comunica que DEMO realizó una transferencia electrónica a su cuenta N° *****0042, por concepto de: una transferencia SINPE."
    [unrelated] = parse(notice(local, subject="Notificación de Transferencia"))
    assert unrelated["template"] != "bac.sinpe.v1"


CYCLE = (
    HEADER
    + f"BAC le comunica que la transferencia SINPE con el número de referencia {REFERENCE}, "
    "se aplicó con éxito en el ciclo del día 15/01/2026, debitando su cuenta IBAN "
    f"{MASKED} un monto de 100.00 Dolares, por concepto de Ejemplo. "
    "Día y hora 15/01/2026 02:31:22 p.m." + END
)
DESTINATION = (
    HEADER
    + "BAC Credomatic le informa que la transferencia SINPE en tiempo real con el número "
    f"de referencia {REFERENCE} se aplicó en la cuenta destino CR0000XXXXXXXXXXXX1234 el "
    f"1/1/2026 a las 1:12 AM, debitando su cuenta IBAN {MASKED} un monto de 100,000.00 "
    "Colones por concepto de Ejemplo." + END
)


@pytest.mark.parametrize(
    ("body", "amount", "currency", "stamp", "destination"),
    [
        (CYCLE, "100.00", "USD", "2026-01-15T14:31:22-06:00", None),
        (DESTINATION, "100000.00", "CRC", "2026-01-01T01:12-06:00", "1234"),
    ],
)
def test_confirmed_debits(
    body: str, amount: str, currency: str, stamp: str, destination: str | None
) -> None:
    [event] = parse(notice(body, body))
    SCHEMA.validate(event)
    assert event["status"] == "parsed" and event["direction"] == "debit"
    assert event["reference"] == REFERENCE and event["account_last4"] == "0000"
    assert event.get("counterparty_account_last4") == destination
    assert event["source"] == {"account_last4": "0000"}
    if destination:
        assert event["destination"] == {"account_last4": destination}
    assert event["concept"] == "Ejemplo"
    assert (event["amount"], event["currency"], event["occurred_at"]) == (
        amount,
        currency,
        stamp,
    )


@pytest.mark.parametrize(
    "body",
    [
        CYCLE.replace("15/01", "16/01", 1),
        CYCLE.replace("se aplicó con éxito", "no se aplicó"),
        CYCLE.replace("Ejemplo.", "Ejemplo USD 4."),
        DESTINATION.replace("se aplicó", "se aplicará"),
        DESTINATION.replace("debitando", "acreditando"),
        DESTINATION.replace("1234", "12345"),
        DESTINATION.replace("Ejemplo.", "Ejemplo. Rechazada."),
    ],
)
def test_uncertain_debits(body: str) -> None:
    [event] = parse(notice(body))
    assert event["status"] == "needs_review"
    SCHEMA.validate(event)


def test_destination_conflict_even_with_same_suffix() -> None:
    [event] = parse(notice(DESTINATION, DESTINATION.replace("CR0000", "CR1000", 1)))
    assert event.get("reason") == "conflicting_bodies"


REJECTED = (
    HEADER + "BAC le comunica que la transferencia SINPE en tiempo real con el número de "
    f"referencia {REFERENCE}, con orden de débito a la cuenta IBAN {MASKED} por un monto de "
    "100.00 Dolares, fue rechazada por el siguiente motivo: Ejemplo. "
    "Día y hora: 15/01/2026 02:31:22 p.m." + END
)


@pytest.mark.parametrize("amount", ["100.00", "1 000,5"])
def test_explicit_decline_only(amount: str) -> None:
    body = REJECTED.replace("100.00", amount)
    [event] = parse(notice(body, body))
    assert event["status"] == "ignored" and event["reason"] == "declined"
    SCHEMA.validate(event)
    assert not {"direction", "account_last4", "amount", "reference"}.intersection(event)


@pytest.mark.parametrize(
    "body",
    [
        REJECTED.replace("fue rechazada", "no fue rechazada"),
        REJECTED.replace("fue rechazada", "fue aprobada"),
        REJECTED.replace("Ejemplo.", "Ejemplo. Se acreditó."),
        REJECTED.replace("Ejemplo.", "Ejemplo USD 5."),
        REJECTED.replace("100.00", "0.00"),
        REJECTED.replace("100.00", "1,000"),
        REJECTED.replace("15/01", "32/01"),
        REJECTED.replace("100.00 Dolares", "100.00"),
    ],
)
def test_not_explicit_decline(body: str) -> None:
    [event] = parse(notice(body))
    assert event["status"] == "needs_review"
    SCHEMA.validate(event)


@pytest.mark.parametrize("other", [CYCLE, REJECTED.replace("100.00", "200.00")])
def test_decline_conflicts(other: str) -> None:
    [event] = parse(notice(REJECTED, other))
    assert event.get("reason") == "conflicting_bodies"


@pytest.mark.parametrize("memo", ["Para compra dolares.", "PARA pago de prueba usd. "])
def test_credit_memo_not_an_amount(memo: str) -> None:
    [event] = parse(notice(CREDIT.replace("prueba SINPE.", memo)))
    assert event["status"] == "parsed"
    assert (event["amount"], event["currency"]) == ("10000.00", "CRC")
    SCHEMA.validate(event)


@pytest.mark.parametrize(
    "memo",
    [
        "Para pago 5 USD.",
        "Para diez dolares.",
        "Para quinientos USD.",
        "Para pago USD. USD 5.",
        "Para pago USD dolares.",
        "Para pago rechazado USD.",
        "Para pago no autorizado USD.",
        "Para pago. Para compra USD.",
        "Para cuenta USD.",
        "Para pago USD",
        "Para USD.",
        "Pago USD.",
    ],
)
def test_unsafe_currency_memo(memo: str) -> None:
    [event] = parse(notice(CREDIT.replace("prueba SINPE.", memo)))
    assert event["status"] == "needs_review"


def test_currency_memo_scope_and_conflict() -> None:
    body = CREDIT.replace("prueba SINPE.", "Para compra USD.")
    for other in (body.replace("acreditó en", "debitó de"), body.replace("Colones", "USD")):
        [event] = parse(notice(other))
        assert event["status"] == "needs_review"
    [conflict] = parse(notice(body, body.replace("USD.", "dolares.")))
    assert conflict.get("reason") == "conflicting_bodies"


@pytest.mark.parametrize(
    ("body", "original"),
    [
        (CREDIT, "10,000.00"),
        (DEBIT, "123.00"),
        (RECEIVED, "123.00"),
        (CYCLE, "100.00"),
        (DESTINATION, "100,000.00"),
    ],
)
def test_sinpe_formats(body: str, original: str) -> None:
    from bancartero.banks.bac.sinpe import parse_sinpe

    [row] = parse_sinpe(body.replace(original, "1\u202f234,5"))
    assert (row["amount_raw"], row["amount"]) == ("1\u202f234,5", "1234.50")
    assert parse_sinpe(body.replace(original, "1,234"))[0]["status"] == "needs_review"


def test_usd_and_private_row() -> None:
    from bancartero.banks.bac.sinpe import parse_sinpe

    body = BODY.replace("Colones", "Dólares").replace("02:31:22 p.m.", "12:31:22 a.m.")
    [row] = parse_sinpe(body)
    for private in ("CR00000000000000000000", "CLIENTE DE PRUEBA"):
        assert private not in json.dumps(row)
    [event] = parse(notice(body))
    assert event["currency"] == "USD"
    assert event["occurred_at"] == "2026-01-15T00:31:22-06:00"
    SCHEMA.validate(event)
