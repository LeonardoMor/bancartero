from email.message import EmailMessage

import pytest
from jsonschema import Draft202012Validator

from bancartero.__main__ import parse
from bancartero.events import Event
from bancartero.schema import schema

NOTICE = """Comprobante Pago de Servicios
Comprobante de pago de servicios Estimado(a) cliente:
Se ha realizado un pago de servicio de Recarga Ejemplo desde Banca Móvil.
A continuación le adjuntamos el comprobante de pago:
Alias: Ejemplo Descripción: Prueba Teléfono: 00000000 Monto a Cargar (CRC): 1500
Fecha de Pago: 2025-12-04 08:15:30.123 Número de autorización: 000000001
Forma de pago: *****0012 Monto: 1,500.00 CRC
Por favor verifique su transacción en el histórico transaccional de nuestra Banca en Línea. Muchas Gracias. Este mensaje es generado por un sistema automático, agradecemos no responder a su dirección. Si necesita ayuda por favor dirija su consulta a Servicio al Cliente. Nota Importante: Para recibir un comprobante con validez legal solicítelo en cualquiera de nuestras sucursales. Descarga nuestras apps 2026 © BAC International Bank. Todos los derechos reservados."""


def event(text: str) -> Event:
    msg = EmailMessage()
    msg["From"] = "comprobante@baccredomatic.com"
    msg["Subject"] = "Notificación de pago"
    msg.set_content(text)
    [row] = parse(msg.as_bytes())
    Draft202012Validator(schema()).validate(row)
    return row


@pytest.mark.parametrize("method", ["*****0012", "*" * 18 + "0012", "123450012"])
def test_service(method: str) -> None:
    row = event(NOTICE.replace("*****0012", method))
    assert row["template"] == "bac.service.v1"
    assert row["kind"] == "service_payment" and row["direction"] == "debit"
    assert row["account_last4"] == "0012" and row["reference"] == "000000001"
    assert row["amount"] == "1500.00" and row["currency"] == "CRC"
    assert row["local_time"] == "2025-12-04T08:15:30.123"
    assert "Ejemplo" not in str(row) and method not in str(row)


@pytest.mark.parametrize("amount", ["1,500", "1\u202f500,0"])
def test_repeated_amount(amount: str) -> None:
    row = event(NOTICE.replace("1500", "1.500,00").replace("1,500.00", amount))
    assert (row["amount_raw"], row["amount"]) == (amount, "1500.00")


@pytest.mark.parametrize("change", ["Monto: 1.00 CRC", "Rechazado", "Pendiente", "otro"])
def test_trailer(change: str) -> None:
    assert event(NOTICE + " " + change)["status"] == "needs_review"


@pytest.mark.parametrize(
    ("old", "new"),
    [
        ("1500", "1400"),
        ("1500", "1 500,01"),
        ("1,500.00", "1.500"),
        ("1,500.00", "0.00"),
        ("CRC", "EUR"),
        ("*****0012", "0012"),
        ("2025-12", "2025-13"),
        ("Ejemplo", "Rechazado"),
        ("Ejemplo", "Programado"),
        (".123", ""),
        ("000000001", "A"),
    ],
)
def test_review(old: str, new: str) -> None:
    row = event(NOTICE.replace(old, new))
    assert row["status"] == "needs_review" and "amount" not in row


@pytest.mark.parametrize(
    ("detail", "echo"),
    [
        ("Servicio: 1 Contrato: 000123", "Contrato: 000123"),
        ("Código de cliente: 00001234", "Cliente: 00001234"),
    ],
)
def test_utility(detail: str, echo: str) -> None:
    text = (
        NOTICE.replace("Recarga Ejemplo", "Proveedor")
        .replace("Teléfono: 00000000 Monto a Cargar (CRC): 1500", detail)
        .replace("CRC\n", "CRC " + echo + "\n")
    )
    assert event(text)["status"] == "parsed"
    assert event(text.replace("1,500.00", "1 500"))["amount_raw"] == "1 500"
    assert event(text.replace("CRC " + echo, "CRC " + echo + "0"))["status"] == "needs_review"
