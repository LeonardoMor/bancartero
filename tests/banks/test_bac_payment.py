import pytest

from bancartero.banks.bac.payment import TEMPLATE

RECEIPT = """Comprobante de pago de tarjeta BAC
Comprobante de pago de tarjeta Tarjeta de crédito
Número: 0000-00**-****-0000 Nombre: CLIENTE / EJEMPLO
Monto del pago: 100,000.00 CRC
Cuenta origen Número: *****1111 Nombre: PERSONA EJEMPLO
Monto del débito: 100,000.00 CRC Tipo de cambio: 1.00
Referencia: 0012 Fecha de pago: 2026/01/02 14:30:02"""


@pytest.mark.parametrize("brand", ["BAC", "BAC - Credomatic", "BAC-Credomatic"])
def test_card_payment(brand: str) -> None:
    rows = TEMPLATE.parse(RECEIPT.replace("BAC", brand))
    assert len(rows[0].pop("_evidence")) == 64
    assert rows == [
        {
            "status": "parsed",
            "account_last4": "1111",
            "instrument_last4": "0000",
            "reference": "0012",
            "local_time": "2026-01-02T14:30:02",
            "amount": "100000.00",
            "amount_raw": "100,000.00",
            "currency": "CRC",
        }
    ]


def test_title_case() -> None:
    assert TEMPLATE.parse(RECEIPT.title()) == TEMPLATE.parse(RECEIPT)


def test_matching_dollars() -> None:
    text = RECEIPT.replace("CRC", "USD").replace("100,000.00", "100000.00", 1)
    (row,) = TEMPLATE.parse(text)
    assert (row["amount"], row["currency"]) == ("100000.00", "USD")


@pytest.mark.parametrize("paid", ["100,000", "100000.0", "100\xa0000,00"])
def test_payment_formats(paid: str) -> None:
    text = RECEIPT.replace("100,000.00", paid, 1).replace("100,000.00", "100.000,00")
    [row] = TEMPLATE.parse(text)
    assert (row["amount_raw"], row["amount"]) == (paid, "100000.00")


def test_payment_scope() -> None:
    assert TEMPLATE.senders == frozenset({"comprobante@baccredomatic.com"})
    assert callable(TEMPLATE.subject)
    assert TEMPLATE.subject("NOTIFICACIÓN DE PAGO")
    assert not TEMPLATE.subject("Notificación de pago de servicios")
    assert TEMPLATE.parse(RECEIPT.replace("de tarjeta", "de servicios")) == []


@pytest.mark.parametrize(
    ("old", "new"),
    [
        ("100,000.00", "100,000.01"),
        ("CRC", "USD"),
        ("1.00 Referencia", "500.00 Referencia"),
        ("100,000.00", "-100,000.00"),
        ("100,000.00", "100000.001"),
        ("100,000.00", "100.000"),
        ("100,000.00", "100,00.00"),
        ("CLIENTE", "CLIENTE USD 100.00"),
        ("CLIENTE", "---"),
        ("CLIENTE", "RECHAZADO"),
        ("CLIENTE", "Pago rechazado"),
        ("PERSONA", "Pago pendiente"),
        ("PERSONA", "Pago programado"),
        ("00**-****", "0000-0000"),
        ("*****1111", "1111"),
        ("0012", "0012 Referencia: 0013"),
        ("01/02", "02/30"),
        ("14:30:02", "14:30"),
        ("14:30:02", "14:30:02."),
    ],
)
def test_invalid_payment(old: str, new: str) -> None:
    text = " ".join(RECEIPT.split()).replace(old, new, 1)
    assert TEMPLATE.parse(text) == [
        {"status": "needs_review", "reason": "invalid_card_payment"}
    ]
