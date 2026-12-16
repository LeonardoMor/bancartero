from email.message import EmailMessage

import pytest

from bancartero.__main__ import parse

CARD = "bcrtarjestcta@bancobcr.com"
SUBJECT = "Notificación de Transacciones BCR"
HEADER = """Transacciones en su tarjeta BCR: ****-****-****-0042
Estimado (a) cliente:
Le informamos la siguiente transacción realizada con su tarjeta BCR :
Detalle de Transacciones
Fecha Autorización No.Referencia Monto Moneda Comercio Estado
"""
ROW = "23/04/2026 13:24:05 976532 000000000087 1,205.30 COLONES CAFÉ DEMO Aprobada"
USD = "23/04/2026 13:25:01 87654321 000000000088 0.01 US DOLLAR TIENDA DEMO Aprobada"


def message(body: str, sender: str = CARD, subject: str = SUBJECT, html: str = "") -> bytes:
    mail = EmailMessage()
    mail["From"] = sender
    mail["Subject"] = subject
    mail.set_content(body)
    if html:
        mail.add_alternative(html, subtype="html")
    return mail.as_bytes()


@pytest.mark.parametrize(
    "word",
    [
        "EXTORNO",
        "CompraReversada",
        "CompraNoAutorizada",
        "CompraContracargo",
        "CompraPendiente",
        "Pago de tarjeta",
        "1234",
    ],
)
def test_unsafe_merchant(word: str) -> None:
    assert (
        parse(message(HEADER + ROW.replace("CAFÉ DEMO", word)))[0]["status"] == "needs_review"
    )


@pytest.mark.parametrize("merchant", ["EL MOLINO", "SAN MARINO"])
def test_merchant_ending_in_no(merchant: str) -> None:
    row = ROW.replace("CAFÉ DEMO", merchant)
    approved, declined = parse(message(HEADER + row + "\n" + row.replace("Aprobada", "Negada")))
    assert approved["status"] == "parsed" and approved["merchant"] == merchant
    assert declined["status"] == "ignored" and declined["reason"] == "declined"


def test_card_rows() -> None:
    raw = message(HEADER + ROW + "\n" + USD)
    first, second = parse(raw)
    assert first == {
        "schema_version": 1,
        "bank": "BCR",
        "template": "bcr.card.v1",
        "event_id": first["event_id"],
        "trust": "unverified",
        "status": "parsed",
        "kind": "card_purchase",
        "direction": "debit",
        "local_time": "2026-04-23T13:24:05",
        "instrument_last4": "0042",
        "reference": "000000000087",
        "amount": "1205.30",
        "amount_raw": "1,205.30",
        "currency": "CRC",
        "merchant": "CAFÉ DEMO",
    }
    assert second == first | {
        "event_id": second["event_id"],
        "local_time": "2026-04-23T13:25:01",
        "reference": "000000000088",
        "amount": "0.01",
        "amount_raw": "0.01",
        "currency": "USD",
        "merchant": "TIENDA DEMO",
    }
    assert first["event_id"] != second["event_id"]
    assert parse(raw) == [first, second]


@pytest.mark.parametrize("currency", ["CORDOBA ORO", "NIO", "EUR"])
def test_mixed_rows(currency: str) -> None:
    denied = USD.replace("Aprobada", "Negada")
    unsupported = ROW.replace("COLONES", currency)
    rows = parse(message(HEADER + "\n".join([ROW, denied, unsupported, USD[:-4], USD])))
    assert [r.get("reason", r["status"]) for r in rows] == [
        "parsed",
        "declined",
        "unsupported_currency",
        "invalid_card_purchase",
        "parsed",
    ]
    assert rows[1]["status"] == "ignored"
    assert all("amount" not in row for row in rows[1:-1])


@pytest.mark.parametrize(
    "bad",
    [
        ROW.replace("23/04", "31/04"),
        ROW.replace(":05 ", " "),
        ROW.replace("000000000087", "00000000087"),
        ROW.replace("976532", "97653"),
        ROW.replace("1,205.30", "0.00"),
        ROW.replace("1,205.30", "1,05.30"),
        ROW.replace("1,205.30", "1205.305"),
        ROW.replace("1,205.30", "1.205"),
        ROW.replace("1,205.30", "1234567890123"),
        ROW.replace("COLONES", ""),
        ROW.replace("CAFÉ DEMO", ""),
        ROW.replace("CAFÉ DEMO", "1234567890123"),
        ROW.replace(" DEMO", " USD 9.99"),
        ROW.replace(" DEMO", " Reversada"),
        ROW.replace(" DEMO", " No"),
        ROW.replace(" DEMO", " Negada"),
        ROW.replace(" DEMO", " Aprobada"),
        ROW + " Negada",
        ROW + "\nEstado: Negada",
        ROW + "\n" + HEADER + USD,
        ROW.replace(" DEMO", "\tEXTRA"),
    ],
)
def test_unsafe_card(bad: str) -> None:
    rows = parse(message(HEADER + bad))
    assert rows and all(row["status"] == "needs_review" for row in rows)


@pytest.mark.parametrize(
    "middle",
    [
        ("", "CRC CAFÉ DEMO"),
        ("CRC CAFÉ DEMO",),
        ("CRC", "CAFÉ", "DEMO"),
        ("CRC", "CAFÉ DEMO", ""),
    ],
)
def test_invalid_html_cells(middle: tuple[str, ...]) -> None:
    cells = ("23/04/2026 13:24:05", "976532", "000000000087", "1,205.30", *middle, "Aprobada")
    html = HEADER.replace("\n", "<br>") + "<table><tr>"
    html += "".join(f"<td>{cell}</td>" for cell in cells) + "</tr></table>"
    mail = EmailMessage()
    mail["From"] = CARD
    mail["Subject"] = SUBJECT
    mail.set_content(html, subtype="html")
    [event] = parse(mail.as_bytes())
    assert event["status"] == "needs_review"
    assert event["reason"] == "invalid_card_purchase"
    assert "currency" not in event


@pytest.mark.parametrize("status", ["Aprobada", "Negada"])
def test_html_evidence(status: str) -> None:
    plain = HEADER + ROW.replace("Aprobada", status)
    cells = [
        "23/04/2026\n13:24:05",
        "976532",
        "000000000087",
        "1,205.30",
        "COLONES",
        "CAFÉ\n\tDEMO",
        status,
    ]
    html = (
        "<title>SOMOS EL BANCO DE COSTA RICA</title>"
        + "".join(f"<div>{line}</div>" for line in HEADER.splitlines())
        + "<table><tr>"
        + "".join(f"<td>{cell}</td>" for cell in cells)
        + "</tr></table>"
        + "<p>En caso de dudas respecto a las transacciones notificadas, escribir al "
        "WhatsApp 2211-1135 y utilice las opciones disponibles.</p>"
    )
    [event] = parse(message(plain, html=html))
    assert event["status"] == ("parsed" if status == "Aprobada" else "ignored")
    assert "976532" not in str(event) and "_evidence" not in event
    [conflict] = parse(message(plain, html=html.replace("976532", "976531")))
    assert conflict["reason"] == "conflicting_bodies"


SINPE = "mensajero@bancobcr.com"
SINPE_SUBJECT = "SINPEMOVIL - Notificación de transacción realizada"


@pytest.mark.parametrize("action", ["debitado de", "acreditado en"])
def test_sinpe_no_currency(action: str) -> None:
    body = f"""Transacción SINPE MÓVIL
Estimado (a): CLIENTE DEMO
Le informamos que se le ha {action} su cuenta BCR la siguiente transacción SINPE Móvil:
Número de referencia: 0000000000000000000000099
Nombre cliente Destino: DEMO
Monto: .50
Motivo: ejemplo
Esta transacción fue realizada el 23/04/2026 a las 9:01 AM"""
    [row] = parse(message(body, SINPE, SINPE_SUBJECT))
    assert row["template"] == "bcr.sinpe.v1"
    assert row["status"] == "needs_review" and row["reason"] == "missing_currency"
    assert not {"currency", "amount", "direction", "_evidence"} & row.keys()
    [whole] = parse(message(body.replace(".50", "5000"), SINPE, SINPE_SUBJECT))
    assert whole["reason"] == "missing_currency"
    other = body.replace(".50", "5,000.00").replace("\n", "<br>")
    [conflict] = parse(message(body, SINPE, SINPE_SUBJECT, other))
    assert conflict["reason"] == "conflicting_bodies"


def test_routing() -> None:
    body = HEADER + ROW
    assert parse(message(body, "other@example.invalid")) == []
    for sender, subject in [(SINPE, SUBJECT), (CARD, SINPE_SUBJECT), (SINPE, SINPE_SUBJECT)]:
        [event] = parse(message(body, sender, subject))
        assert event["template"] == "bcr.review.v1"


@pytest.mark.parametrize(
    ("token", "amount"), [("1,205", "1205.00"), ("1\xa0205,3", "1205.30"), ("205", "205.00")]
)
def test_tabular_plain(token: str, amount: str) -> None:
    row = "23/04/2026 13:24:05\t976532\t000000000087\t1,205.30\tCRC\tCAFÉ DEMO\tAprobada"
    row = row.replace("1,205.30", token)
    [event] = parse(message(HEADER + row))
    assert event["amount_raw"] == token and event["amount"] == amount
    assert event["currency"] == "CRC" and event["merchant"] == "CAFÉ DEMO"
    [bad] = parse(message(HEADER + row.replace("CRC\t", "\tCRC ")))
    assert bad["status"] == "needs_review"
