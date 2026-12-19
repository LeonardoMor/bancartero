from email.message import EmailMessage

import pytest
from jsonschema import Draft202012Validator

from bancartero.events import Event
from bancartero.parser import parse
from bancartero.schema import schema

SENDER = "multimoneycr@multimoney.com"
FIRST = "Compraste con tu multimoney VISA"
SECOND = "Tu compra fue realizada"
DETAILS = (
    "Fecha: 22-03-2025, 14:03:04 Monto compra: ¢2,000.00 Monto total: ¢2,000.00 "
    "Comercio: EXAMPLE MARKET CR Nueva cuota: ¢170.00 "
)
OLD = (
    "Hola Ana Ejemplo, Hiciste una compra con tu multimoney VISA "
    + DETAILS
    + "Fecha de pago nueva cuota: 22-04-2025 ¿No fuiste vos? Contactá a soporte."
)
NEW = (
    "Tu compra fue realizada ¡Hola Ana Ejemplo! Aquí te compartimos los detalles de tu compra "
    "con MultiMoney Visa: "
    + DETAILS.replace("Monto compra", "Monto de la compra")
    + "Fecha de pago de la nueva cuota: 22-04-2025 ¿No reconocés esta compra? Ayuda."
)
STAR = NEW.replace("cuota: 22", "cuota*: 22").replace(
    "¿No", "*La cuota puede variar en caso de tener montos flotantes. ¿No"
)


def event(subject: str, body: str, alternative: str) -> Event:
    msg = EmailMessage()
    msg["From"] = SENDER
    msg["Subject"] = subject
    msg.set_content(body, cte="quoted-printable")
    msg.add_alternative(f"<p>{alternative}</p>", subtype="html", cte="base64")
    (result,) = parse(msg.as_bytes())
    Draft202012Validator(schema()).validate(result)
    return result


@pytest.mark.parametrize(("body", "subject"), [(OLD, FIRST), (NEW, SECOND), (STAR, SECOND)])
def test_purchase(body: str, subject: str) -> None:
    from bancartero.banks.multimoney.card import TEMPLATE

    (row,) = TEMPLATE.parse(body)
    assert {k: v for k, v in row.items() if not k.startswith("_")} == {
        "status": "parsed",
        "currency": "CRC",
        "amount": "2000.00",
        "amount_raw": "2,000.00",
        "local_time": "2025-03-22T14:03:04",
        "merchant": "EXAMPLE MARKET CR",
    }
    assert callable(TEMPLATE.subject) and TEMPLATE.subject(subject)
    assert not TEMPLATE.subject("Re: " + FIRST)
    assert TEMPLATE.headers_match and TEMPLATE.headers_match(SENDER, subject, row)
    other = FIRST if subject == SECOND else SECOND
    result = event(subject, body, body)
    assert result["template"] == "multimoney.card.v1" and result["status"] == "parsed"
    assert result["kind"] == "card_purchase" and result["direction"] == "debit"
    assert not {"reference", "instrument_last4", "_evidence", "_subject"}.intersection(result)
    assert event(other, body, body)["reason"] == "conflicting_headers"
    assert event("Reversamos tu compra", body, body)["status"] == "needs_review"
    assert not TEMPLATE.headers_match("other@example.invalid", subject, row)


@pytest.mark.parametrize(
    "body",
    [
        OLD.replace("total: ¢2", "total: ¢3"),
        OLD.replace("total: ¢2,000.00", "total: ¢2000,01"),
        NEW.replace("170.00", "1.700"),
        NEW.replace("170.00", "1234567890123"),
        OLD.replace("2,000.00", "1234567890123"),
        OLD.replace("¢", "$"),
        NEW.replace("2,000.00", "20,00.00"),
        NEW.replace("2,000.00", "0.00"),
        OLD.replace("14:03", "24:03"),
        NEW.replace("22-04", "31-04"),
        OLD.split("Nueva cuota")[0],
        NEW.split("compra?")[0],
        STAR.replace("cuota*", "cuota"),
        STAR.replace("flotantes.", "flotantes"),
        NEW.replace("Monto de la compra", "Monto compra"),
        OLD + " " + OLD,
        NEW + " Monto total: ¢100.00",
        OLD + " Compra reversada",
        OLD + " Transacción no aprobada",
        OLD + " Compra revertida",
        NEW + " Compra rechazada",
        NEW + " Compra inválida",
        OLD + " Compra sin aprobación",
        OLD + " Compra no exitosa",
        OLD.replace("EXAMPLE", "CRÉDITO"),
        STAR + " Estado: rechazada",
        OLD + " Compra no se realizó",
        NEW + " Compra no se realizó",
        STAR + " La operación no se pudo procesar",
        OLD + " Compra no completada",
        STAR + " Compra incompleta",
        NEW + " Compra no acreditada",
        NEW + " CompraEstado: indeterminado",
        OLD.replace("Ana", "DEVOLUCIÓN"),
        NEW.replace("EXAMPLE", "NO AUTORIZADA"),
        NEW.replace("EXAMPLE", "PENDIENTE"),
        OLD.replace("EXAMPLE", "REEMBOLSO"),
        OLD.replace("EXAMPLE", "1234 5678 9012 3456"),
        NEW.replace("EXAMPLE", "cliente@example.invalid"),
        OLD.replace("EXAMPLE", "USD 100.00"),
    ],
)
def test_unsafe_purchase(body: str) -> None:
    from bancartero.banks.multimoney.card import TEMPLATE

    assert TEMPLATE.parse(body) == [
        {"status": "needs_review", "reason": "invalid_card_purchase"}
    ]


@pytest.mark.parametrize("field", ["170.00", "22-04", "Ana"])
def test_private_evidence(field: str) -> None:
    changed = {"170.00": "171.00", "22-04": "23-04", "Ana": "Eva"}
    result = event(SECOND, NEW, NEW.replace(field, changed[field]))
    assert result["reason"] == "conflicting_bodies"
    assert "amount" not in result


@pytest.mark.parametrize("raw", ["2,000", "2 000,0", "2000", "2.000,00"])
@pytest.mark.parametrize("installment", ["170", "0.00"])
def test_numeric_total(raw: str, installment: str) -> None:
    body = NEW.replace("2,000.00", raw, 1).replace("170.00", installment)
    row = event(SECOND, body, body)
    assert (row["amount_raw"], row["amount"]) == (raw, "2000.00")


def test_support_copy_is_not_transaction_evidence() -> None:
    from bancartero.banks.multimoney.card import TEMPLATE

    body = OLD + " Bloqueá tu tarjeta de crédito desde la app."
    assert TEMPLATE.parse(body) == TEMPLATE.parse(OLD)
    assert TEMPLATE.parse("Anulación de compra Multimoney VISA") == []
