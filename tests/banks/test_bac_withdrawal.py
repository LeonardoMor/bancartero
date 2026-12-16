import pytest

from bancartero.banks.bac.withdrawal import CODE, TEMPLATE

CONFIRMED = """Aviso: Retiro sin tarjeta exitoso Estimado(a) CLIENTE EJEMPLO:
BAC le informa se retiró éxitosamente dinero sin tarjeta para el código que usted creó
con las siguientes características: Monto: 10,000.00 CRC
Fecha y hora en qué se retiró el dinero: 12/01/2026 12:34:56
Descripción del código creado: Retiro sin tarjeta
Lugar donde se retiró el dinero: EJEMPLO - ATM 1 Muchas gracias."""


def test_confirmed() -> None:
    rows = TEMPLATE.parse(CONFIRMED)
    assert len(rows[0].pop("_evidence")) == 64
    assert rows == [
        {
            "status": "parsed",
            "amount": "10000.00",
            "amount_raw": "10,000.00",
            "currency": "CRC",
            "local_time": "2026-01-12T12:34:56",
        }
    ]


@pytest.mark.parametrize("amount", ["10,000", "10,000.0", "10\u202f000,00"])
def test_cash_formats(amount: str) -> None:
    [row] = TEMPLATE.parse(CONFIRMED.replace("10,000.00", amount))
    assert (row["amount_raw"], row["amount"]) == (amount, "10000.00")


def test_bank_capitalization() -> None:
    assert (
        TEMPLATE.parse(
            CONFIRMED.replace("creado: Retiro sin tarjeta", "creado: RETIRO SIN TARJETA")
        )[0]["status"]
        == "parsed"
    )


def test_description() -> None:
    for parser, body, status in [(CODE, CREATED, "ignored"), (TEMPLATE, CONFIRMED, "parsed")]:
        text = body.replace("creado: Retiro sin tarjeta", "creado: Ejemplo")
        assert parser.parse(text)[0]["status"] == status
        for unsafe in ("Reversado", "Pendiente", "USD 100", "Retiro sin tarjeta exitoso"):
            assert not parser.parse(text.replace("creado: Ejemplo", "creado: " + unsafe))


def test_footer_must_not_swallow_unknown_text() -> None:
    assert not TEMPLATE.parse(
        CONFIRMED + " ¿Tiene dudas sobre esta transacción? Operación suspendida"
    )


def test_scope() -> None:
    assert TEMPLATE.senders == frozenset(
        {"alerta@baccredomatic.com", "notificacion@baccredomatic.com"}
    )
    assert callable(TEMPLATE.subject)
    assert TEMPLATE.subject("RETIRO SIN TARJETA RETIRADO")
    assert not TEMPLATE.subject("Creación de retiro sin tarjeta")
    assert callable(CODE.subject) and CODE.subject("Creación de retiro sin tarjeta")
    assert CODE.subject("Creacio\u0301n de retiro sin tarjeta")
    assert not TEMPLATE.subject("Retiro sin tarjeta retirado mañana")
    assert not TEMPLATE.subject("Creacion de retiro sin tarjeta")


@pytest.mark.parametrize(
    "footer",
    [
        "¿Tiene dudas sobre esta transacción? Llame al 0000-0000.",
        "Este mensaje es generado por un sistema automático, agradecemos no responder.",
        "Este mensaje es generado por un servicio automático.",
    ],
)
def test_branded_with_footer(footer: str) -> None:
    text = CONFIRMED.replace("BAC", "BAC Credomatic").replace("10,000.00 CRC", "20.00 USD")
    (row,) = TEMPLATE.parse(f"Notificación de retiro sin tarjeta {text} {footer}")
    assert (row["amount"], row["currency"]) == ("20.00", "USD")


@pytest.mark.parametrize(
    ("old", "new"),
    [
        ("exitoso", "pendiente"),
        ("se retiró éxitosamente", "no se retiró"),
        ("CLIENTE", "RECHAZADO"),
        ("ATM", "programado"),
        ("ATM", "pendiente"),
        ("gracias.", "gracias. Este mensaje es generado por un reverso automático."),
        ("ATM", "será retirado"),
        ("CLIENTE EJEMPLO", "---"),
        ("EJEMPLO - ATM 1", "---"),
        ("ATM", "Monto: 1.00 CRC"),
        ("ATM", "Referencia 123"),
        ("10,000.00", "10,000.001"),
        ("10,000.00", "10.000"),
        ("ATM", "ATM 1 000"),
        ("10,000.00", "-100.00"),
        ("10,000.00", "0.00"),
        ("10,000.00", "10,00.00"),
        ("Monto:", "Monto: 2.00 CRC Monto:"),
        ("12/01", "31/02"),
        ("12:34:56", "12:34"),
        ("gracias.", "gracias. Campo: nuevo"),
        ("gracias.", "gracias. ¿Tiene dudas sobre esta transacción? Monto: 1.00 USD"),
        ("gracias.", "gracias. Este mensaje es generado por un sistema automático. Reversado"),
    ],
)
def test_invalid_confirmation(old: str, new: str) -> None:
    assert TEMPLATE.parse(CONFIRMED.replace(old, new, 1)) == []


CREATED = """Aviso: Creación retiro sin tarjeta Estimado(a) CLIENTE:
BAC le informa que creó un código que puede ser utilizado para retirar dinero sin tarjeta.
El código tiene las siguientes características: Monto: 10,000.00 CRC
Validez: Para ser retirado el 1/02/2026 * Descripción del código creado: Retiro sin tarjeta"""


@pytest.mark.parametrize(
    "text",
    [
        CREATED,
        CREATED.replace("10,000.00", "10 000"),
        CREATED + " Recuerde que el código de retiro es de un solo uso.",
        "Notificación de retiro sin tarjeta "
        + CREATED.replace("BAC", "BAC Credomatic")
        + " Recuerde que debe compartir el código únicamente con el beneficiario.",
    ],
)
def test_code_creation(text: str) -> None:
    for example in (
        text,
        text.replace("2026 *", "2026*").replace("Creación retiro", "Creación Retiro"),
    ):
        [row] = CODE.parse(example)
        assert len(row.pop("_evidence")) == 64
        assert row == {"status": "ignored", "reason": "code_created"}
    assert CODE.can_ignore and not TEMPLATE.can_ignore


@pytest.mark.parametrize(
    "text",
    [
        CREATED + " " + CONFIRMED,
        CREATED + " Recuerde que se retiró el dinero.",
        CREATED + " Recuerde: Monto: 2.00 CRC",
        CREATED + " Retiro sin tarjeta exitoso",
        CREATED + " Recuerde que el dinero ya fue retirado.",
        CREATED + " Recuerde que se completó la transacción.",
        CREATED.replace("1/02", "30/02"),
        CREATED.replace("10,000.00", "0.00"),
        CREATED.replace("CLIENTE", "CANCELADO"),
    ],
)
def test_unclear_creation(text: str) -> None:
    assert CODE.parse(text) == []
