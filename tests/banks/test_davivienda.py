"""Fictional Movo notices; see THIRD_PARTY_NOTICES."""

from email.message import EmailMessage

import pytest
from jsonschema import Draft202012Validator

from bancartero.__main__ import parse
from bancartero.events import Event
from bancartero.schema import schema

DEBIT = (
    "TRANSACCIÓN DAVIVIENDA 15/01/2026 10:30:22 AM",
    """Estimado(a) Cliente CLIENTE DE PRUEBA
Davivienda le informa que se realizó un débito en su cuenta de ahorros terminada en 0000
Fecha y hora: 15/01/2026, a las 10:30:15
Monto: CRC 12500.00
Concepto: Transferencia SINPE
Referencia: [0000001]
En Davivienda estamos a su servicio.
Este mensaje es generado automáticamente. Si usted no reconoce esta transacción, por favor comuníquese de inmediato a través de cualquiera de los siguientes canales:
Teléfono Rojo: 2287-1111
Chat de atención en línea
Correo electrónico: CostaRica_Clientes@davivienda.cr""",
)
CREDIT = (
    "TRANSACCIÓN DAVIVIENDA 31/01/2026 23:49:50 PM",
    """Estimado(a) Cliente CLIENTE DE PRUEBA
Davivienda le informa que se realizó un crédito en su cuenta de ahorros terminada en 0000
Fecha y hora: 31/01/2026, a las 23:49:21
Monto: CRC 1.50
Concepto: Pago intereses
Referencia: [0000001]
En Davivienda estamos a su servicio.
Este mensaje es generado automáticamente. Si usted no reconoce esta transacción, por favor comuníquese de inmediato a través de cualquiera de los siguientes canales:
Teléfono Rojo: 2287-1111
Chat de atención en línea
Correo electrónico: CostaRica_Clientes@davivienda.cr""",
)
CARD = (
    "Notificación por transacción de Davivienda 17/01/2026 18:15:46 PM",
    """Estimado(a) Cliente CLIENTE DE PRUEBA
Davivienda le informa que se realizó una transacción en:
Comercio: RESTAURANTE DE PRUEBA
Ciudad y País: ALAJUELA, CR
Fecha y Hora: 17/01/2026, a las 18:15:31
Marca de Tarjeta: Tarjeta VISA terminada en *0000
Autorización: 000000
Referencia: 0000001
Monto: CRC 8750.00
En Davivienda estamos a su servicio.
Este mensaje es generado automáticamente. Si usted no reconoce esta transacción, por favor comuníquese de inmediato a través de cualquiera de los siguientes canales:
Teléfono Rojo: 2287-1111
Chat de atención en línea
Correo electrónico: CostaRica_Clientes@davivienda.cr""",
)
TRANSFER = (
    "TRANSFERENCIA REALIZADA | 15/01/2026 12:11:46 p.m.",
    """Estimado cliente
Deseamos notificarle que se realizó la siguiente transacción:
Cuenta origen: CTE - CR00000000000000000000 CRC EMPRESA DE PRUEBA SOCIEDAD ANONIMA
Cuenta destino: AHO - CR00000000000000000001 CRC CLIENTE DE PRUEBA
Monto: 250000.00 CRC
Fecha y hora: 15/01/2026 12:11:46 PM
No. Comprobante: 0000000000000000000000001
Detalle: PAGO DE PRUEBA
En Davivienda estamos a su servicio.
Este mensaje es generado de forma automática, si usted no realizó esta solicitud, por su seguridad favor comunicarse de inmediato a nuestro teléfono rojo al 2287-1111 o visite cualquiera de nuestras sucursales.""",
)


def event(
    case: tuple[str, str],
    *,
    html: str | None = None,
    sender: str = "bancavirtual@davivienda.cr",
) -> Event:
    msg = EmailMessage()
    msg["From"] = sender
    msg["Subject"] = case[0]
    msg.set_content(case[1])
    if html is not None:
        msg.add_alternative("<p>" + html + "</p>", subtype="html")
    [row] = parse(msg.as_bytes())
    Draft202012Validator(schema()).validate(row)
    assert row.pop("event_id")
    return row


@pytest.mark.parametrize(
    "case,direction,amount,stamp",
    [
        (DEBIT, "debit", "12500.00", "2026-01-15T10:30:15"),
        (CREDIT, "credit", "1.50", "2026-01-31T23:49:21"),
    ],
)
def test_account(case: tuple[str, str], direction: str, amount: str, stamp: str) -> None:
    assert event(case, html=case[1]) == {
        "bank": "Davivienda",
        "schema_version": 1,
        "trust": "unverified",
        "template": "davivienda.account.v1",
        "kind": "account_movement",
        "direction": direction,
        "amount": amount,
        "amount_raw": amount,
        "local_time": stamp,
        "reference": "0000001",
        "currency": "CRC",
        "account_last4": "0000",
        "status": "parsed",
    }


@pytest.mark.parametrize(
    "text",
    [
        "ReintegroTarjeta",
        "EXTORNO",
        "CONTRACARGO",
        "CompraExtornada",
        "CompraContracargo",
        "CompraDevuelta",
        "CompraReembolsada",
        "CompraDeclined",
        "RetiroATM",
        "CompraSinAprobar",
        "CompraFalló",
        "CompraNoAutorizada",
        "CompraDenegada",
        "CompraRefund",
        "CompraCrédito",
        "Pago de tarjeta",
        "Abono a tarjeta",
        "Compra en espera",
    ],
)
def test_card_unsafe(text: str) -> None:
    assert event((CARD[0], CARD[1].replace("RESTAURANTE", text)))["status"] == "needs_review"


@pytest.mark.parametrize(
    "case,old,raw,amount",
    [(DEBIT, "12500.00", "12\xa0500,5", "12500.50"), (CARD, "8750.00", "8750", "8750.00")],
)
def test_amount(case: tuple[str, str], old: str, raw: str, amount: str) -> None:
    row = event((case[0], case[1].replace(old, raw)))
    assert (row["amount_raw"], row["amount"]) == (raw, amount)


def test_unrelated() -> None:
    from bancartero.banks.davivienda import account, card

    assert account.parse_account(CARD[1]) == []
    assert card.parse_card(DEBIT[1]) == []


@pytest.mark.parametrize("case", [DEBIT, CARD])
def test_header_date(case: tuple[str, str]) -> None:
    for subject in (
        case[0].replace("2026", "2025"),
        case[0].replace("/01/", "/00/"),
        case[0].replace(":", ":99", 1),
    ):
        assert event((subject, case[1]))["status"] == "needs_review"


def test_card() -> None:
    assert event(CARD, html=CARD[1]) == {
        "bank": "Davivienda",
        "schema_version": 1,
        "trust": "unverified",
        "template": "davivienda.card.v1",
        "kind": "card_purchase",
        "direction": "debit",
        "merchant": "RESTAURANTE DE PRUEBA",
        "amount": "8750.00",
        "amount_raw": "8750.00",
        "local_time": "2026-01-17T18:15:31",
        "reference": "0000001",
        "currency": "CRC",
        "instrument_last4": "0000",
        "status": "parsed",
    }


@pytest.mark.parametrize("case", [DEBIT, CREDIT, CARD])
def test_usd(case: tuple[str, str]) -> None:
    assert event((case[0], case[1].replace("CRC ", "USD ")))["currency"] == "USD"


@pytest.mark.parametrize(
    "holder", ["EMPRESA DE PRUEBA SOCIEDAD ANONIMA", "CLIENTE DE PRUEBA", ""]
)
def test_no_ownership_guess(holder: str) -> None:
    row = event(
        (TRANSFER[0], TRANSFER[1].replace("EMPRESA DE PRUEBA SOCIEDAD ANONIMA", holder))
    )
    assert row["template"] == "davivienda.transfer.v1" and row["reason"] == "unclear_direction"
    assert row["status"] == "needs_review" and not {
        "direction",
        "amount",
        "account_last4",
    }.intersection(row)


@pytest.mark.parametrize(
    "case,old,new",
    [
        (DEBIT, "débito", "movimiento"),
        (CREDIT, "crédito", "crédito pendiente"),
        (CREDIT, "1.50", "0.00"),
        (DEBIT, "12500.00", "12,50.00"),
        (DEBIT, "12500.00", "1,250"),
        (CARD, "8750.00", "8.750"),
        (CARD, "8750.00", "1234567890123"),
        (DEBIT, "CRC", "EUR"),
        (DEBIT, "15/01", "31/02"),
        (DEBIT, "SINPE", "SINPE anulada"),
        (DEBIT, "0000\n", "00001\n"),
        (DEBIT, "0000001", ""),
        (CREDIT, "Pago intereses", "Monto: USD 2.00"),
        (CARD, "VISA", "desconocida"),
        (CARD, "8750.00", "-8750.00"),
        (CARD, "18:15", "24:15"),
        (CARD, "0000001", "ABC"),
        (CARD, "RESTAURANTE", "1234567890123456"),
        (CARD, "RESTAURANTE", "Rechazada"),
        (CARD, "RESTAURANTE", "CompraReversada"),
        (CARD, "CLIENTE DE PRUEBA", "No aprobada"),
        (CARD, "RESTAURANTE", "DEVOLUCIÓN"),
        (CARD, "ALAJUELA", "Pendiente"),
        (CARD, "RESTAURANTE", "Monto: CRC 12.00"),
        (CARD, "0000001", "0000001 Referencia: 0000002"),
    ],
)
def test_bad_body(case: tuple[str, str], old: str, new: str) -> None:
    assert old in case[1]
    row = event((case[0], case[1].replace(old, new)))
    assert row["status"] == "needs_review" and "amount" not in row


@pytest.mark.parametrize(
    "case,old,new",
    [
        (DEBIT, "SINPE", "local"),
        (CARD, "000000\n", "111111\n"),
        (CARD, "ALAJUELA", "CARTAGO"),
        (CARD, "VISA", "MASTERCARD"),
    ],
)
def test_mime_conflict(case: tuple[str, str], old: str, new: str) -> None:
    assert event(case, html=case[1].replace(old, new))["reason"] == "conflicting_bodies"


@pytest.mark.parametrize("case", [DEBIT, CARD])
def test_boundaries(case: tuple[str, str]) -> None:
    sub, body = case
    for other in [
        ("Re: " + sub, body),
        ("Aviso", body),
        (sub, body + body),
        (sub, body + " Anulada"),
        (sub, body + TRANSFER[1]),
        (sub, body.split("En Davivienda")[0]),
    ]:
        assert event(other)["status"] == "needs_review"
    m = EmailMessage()
    m["From"] = "other@example.org"
    m["Subject"] = sub
    m.set_content(body)
    assert parse(m.as_bytes()) == []


# Observed account layouts, using Movo's public values instead of private identifiers.
@pytest.mark.parametrize("short_hour", [True, False])
def test_six_digit_account_reference(short_hour: bool) -> None:
    subject, text = DEBIT
    if short_hour:
        subject = subject.replace("10:30", "9:30")
        text = text.replace("10:30", "09:30")
    row = event((subject, text.replace("[0000001]", "[000001]")))
    assert row["status"] == "parsed" and row["reference"] == "000001"
    assert row["direction"] == "debit" and row["currency"] == "CRC"


def test_account_card_repayment() -> None:
    subject, text = DEBIT
    text = text.replace("Transferencia SINPE", "Pago tarjeta").replace("[0000001]", "[000001]")
    row = event((subject.replace("10:30", "9:30"), text.replace("10:30", "09:30")))
    assert row["status"] == "needs_review" and row["reason"] == "possible_card_repayment"
    assert "amount" not in row and "direction" not in row
