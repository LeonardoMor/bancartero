from email.message import EmailMessage

import pytest
from jsonschema import Draft202012Validator

from bancartero.events import Event
from bancartero.parser import parse
from bancartero.schema import schema

TITLE = "Transacción realizada"
DETAILS = "Conocé más detalles sobre la operación realizada : Resumen de operación: "
HEADER = "Transacción realizada Hola Ana, "
REF = "0" * 24 + "1"
FIELDS = "Monto: ¢1,250.50 Fecha: 16/02/2026 13:05:00 Referencia: " + REF
FOOTER = " Recordá que en la app recibís tres veces más intereses por tus ahorros."
CREDIT = (
    HEADER
    + "Recepción de fondos "
    + DETAILS
    + "Concepto: Ejemplo "
    + FIELDS
    + " Cuenta origen: Titular: Ejemplo Uno Cuenta: CRC CR****0001"
    + " Cuenta destino: Titular: Ana Ejemplo Cuenta: CRC CR****0002"
    + FOOTER
)
DEBIT = (
    HEADER
    + "Notificación de transferencia Te informamos que se aplicó un débito en tiempo real a tu cuenta. "
    + DETAILS
    + "Cuenta: CR00****0003 Concepto: Débito aplicado por otra entidad financiera "
    + FIELDS
    + FOOTER
)
SEP = " " + "-" * 50 + " "
OLD = (
    "¡Hola!Ana Recepción de fondos Resumen de Operación Concepto Ejemplo"
    + SEP
    + "Monto ¢1,250.50"
    + SEP
    + "Fecha 16/02/2026 13:05:00"
    + SEP
    + "Referencia "
    + REF
    + " Cuenta Origen Titular Ejemplo Uno"
    + SEP
    + "Cuenta CRC CR"
    + "0" * 19
    + "1"
    + " Cuenta Destino Titular Ana Ejemplo"
    + SEP
    + "Cuenta CRC CR"
    + "0" * 19
    + "2"
    + " Encontranos por tu canal favorito Teléfono"
)


def event(text: str, subject: str = TITLE, alt: str | None = None) -> Event:
    msg = EmailMessage()
    msg["From"] = "MultiMoney <multimoneycr@multimoney.com>"
    msg["Subject"] = subject
    msg.set_content(text, cte="quoted-printable")
    if alt:
        msg.add_alternative("<p>" + alt + "</p>", subtype="html", cte="base64")
    [row] = parse(msg.as_bytes())
    Draft202012Validator(schema()).validate(row)
    return row


@pytest.mark.parametrize(
    ("text", "direction", "suffix"),
    [(CREDIT, "credit", "0002"), (DEBIT, "debit", "0003"), (OLD, "credit", "0002")],
)
@pytest.mark.parametrize("usd", [True, False])
def test_transfer(text: str, direction: str, suffix: str, usd: bool) -> None:
    title = "¡Transferencia Exitosa!" if text == OLD else TITLE
    if usd:
        text = text.replace("CRC", "USD").replace("¢", "$")
    row = event(text, title, text)
    assert row["template"] == "multimoney.transfer.v1"
    assert row["status"] == "parsed" and row["trust"] == "unverified"
    assert row["direction"] == direction and row["account_last4"] == suffix
    assert row["local_time"] == "2026-02-16T13:05:00" and row["reference"] == REF
    assert row["amount"] == "1250.50" and row["currency"] == ("USD" if usd else "CRC")
    assert row["amount_raw"] == "1,250.50"
    assert "CR0000" not in str(row) and "CR****" not in str(row)
    if direction == "debit":
        assert row["source"] == {"account_last4": suffix}
        assert "destination" not in row
        assert row["concept"] == "Débito aplicado por otra entidad financiera"
    else:
        assert row["concept"] == "Ejemplo"
        assert row["counterparty_account_last4"] == "0001"
        assert row["source"] == {"holder": "Ejemplo Uno", "account_last4": "0001"}
        assert row["destination"] == {"holder": "Ana Ejemplo", "account_last4": "0002"}


@pytest.mark.parametrize(
    "concept,currency",
    [("INVERSIÓN VISTA SMART", "CRC"), ("INVERSIÓN VISTA SMART Ejemplo", "USD")],
)
def test_smart_deposit(concept: str, currency: str) -> None:
    text = CREDIT.replace("Recepción de fondos", "Notificación de transferencia").replace(
        "Concepto: Ejemplo", f"Concepto: {concept}"
    )
    if currency == "USD":
        text = text.replace("CRC", "USD").replace("¢", "$")
    row = event(text, alt=text)
    assert row["status"] == "parsed" and row["direction"] == "credit"
    assert row["account_last4"] == "0002" and row["currency"] == currency
    assert row["amount"] == "1250.50" and row["reference"] == REF
    assert row["concept"] == concept
    assert row["counterparty_account_last4"] == "0001"
    assert row["source"] == {"holder": "Ejemplo Uno", "account_last4": "0001"}
    assert row["destination"] == {"holder": "Ana Ejemplo", "account_last4": "0002"}


@pytest.mark.parametrize(
    "text",
    [
        CREDIT.replace("Recepción de fondos", "Notificación de transferencia"),
        CREDIT.replace("CRC CR****0001", "USD CR****0001"),
        CREDIT.replace("CR****0001", "CR0001"),
        CREDIT.replace("16/02", "31/02"),
        CREDIT.replace("Ejemplo ", "Extorno ", 1),
        CREDIT.replace("Concepto:", "Concepto: ANULADO"),
        CREDIT.replace(FOOTER, " Pendiente"),
        CREDIT + CREDIT,
        CREDIT.replace("Concepto:", "Concepto: NO ACREDITAR"),
        CREDIT.replace("Concepto:", "Concepto: NO FUE APLICADA"),
        CREDIT.replace("Concepto:", "Concepto: Reintegro"),
        DEBIT + " monto: $200.00",
        DEBIT + " Operación sin aprobar",
        DEBIT + " Operaciónsin aprobar",
        DEBIT + " No autorizado",
        CREDIT + " Estado: en espera",
        DEBIT + " Estado: no completada",
        CREDIT + " Transferencia no completada",
        DEBIT + " Estado: indeterminado",
        CREDIT + " Operación incompleta",
        CREDIT.replace("¢", ""),
        DEBIT.replace("1,250.50", "0.00"),
        CREDIT.replace("¢", "$"),
        DEBIT.replace("1,250.50", "1234567890123"),
        DEBIT.replace("1,250.50", "1.250"),
        DEBIT.replace("1,250.50", "125,0.50"),
        DEBIT.replace("1,250.50", "1,250.501"),
        DEBIT.replace("aplicó", "rechazó"),
        DEBIT.replace(REF, REF + "1"),
        DEBIT.replace("****", ""),
        DEBIT.replace("Débito aplicado", "Crédito aplicado"),
        DEBIT.replace("13:05:00", "25:05:00"),
        DEBIT.replace(FOOTER, ""),
        DEBIT + " Transacción rechazada",
        OLD,
    ],
)
def test_unsafe(text: str) -> None:
    assert event(text)["status"] == "needs_review"


@pytest.mark.parametrize(
    "raw,amount",
    [("1,250", "1250.00"), ("0,05", "0.05"), ("1\u202f250.5", "1250.50"), ("1250", "1250.00")],
)
def test_receipt_amount(raw: str, amount: str) -> None:
    row = event(CREDIT.replace("1,250.50", raw))
    assert (row["amount_raw"], row["amount"]) == (raw, amount)


def test_alternatives() -> None:
    assert (
        event(CREDIT, alt=CREDIT.replace("Ejemplo Uno", "Otro"))["reason"]
        == "conflicting_bodies"
    )
    assert event(DEBIT, alt=DEBIT.replace("CR00", "CR01"))["reason"] == "conflicting_bodies"


@pytest.mark.parametrize(
    "subject",
    [
        "Anulación de compra Multimoney VISA",
        "Reversamos tu compra",
        "Notificación de transferencia",
    ],
)
def test_other(subject: str) -> None:
    assert event(CREDIT, subject)["status"] == "needs_review"
