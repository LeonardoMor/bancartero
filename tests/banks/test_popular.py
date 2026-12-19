from email.message import EmailMessage

import pytest

from bancartero.__main__ import parse
from bancartero.events import Event

CARD = "tarjetaBPnotifica@bancopopularinforma.fi.cr"
NOTICE = "BPNotifica@bpdc.fi.cr"
PURCHASE = "Transacción Tarjeta Crédito VISA BP"
BODY = """Estimado (a) cliente,
El Banco Popular le informa de la transacción realizada en LIBRERIA LUNA   HEREDIA CR
el 08/03/2026 a las 21:04, con la tarjeta VISA ORO PREF. SIN P 0427,
Auth # 123456, Ref # 000000004321, por 1,234.56Colones
Cualquier duda o consulta sobre la transacción, comuníquese al teléfono 800-257-0422, cuyo horario de atención es 24/7, los 365 días del año. También puede escribir al correo electrónico CallCenter800Tarjetas@bp.fi.cr, el cual tiene un horario de atención de lunes a viernes de 8:00am a 4:30pm, el tiempo de respuesta promedio es de 1 día hábil."""


def mail(sender: str, subject: str, body: str, alt: str = "") -> list[Event]:
    msg = EmailMessage()
    msg["From"] = sender
    msg["Subject"] = subject
    msg.set_content(body)
    if alt:
        msg.add_alternative(alt.replace("\n", "<br>"), subtype="html")
    return parse(msg.as_bytes())


def check(rows: list[Event], **expected: object) -> None:
    (row,) = rows
    assert row == dict(
        expected,
        bank="Banco Popular",
        schema_version=1,
        trust="unverified",
        status="parsed",
        event_id=row["event_id"],
    )


@pytest.mark.parametrize(("label", "currency"), [("Colones", "CRC"), ("Dolares US", "USD")])
def test_purchase(label: str, currency: str) -> None:
    body = BODY.replace("Colones", label)
    check(
        mail(CARD, PURCHASE, body, body),
        template="popular.card.v1",
        kind="card_purchase",
        direction="debit",
        local_time="2026-03-08T21:04",
        instrument_last4="0427",
        reference="000000004321",
        merchant="LIBRERIA LUNA HEREDIA CR",
        amount="1234.56",
        amount_raw="1,234.56",
        currency=currency,
    )


@pytest.mark.parametrize("old", [True, False])
def test_short_notice(old: bool) -> None:
    line = (
        BODY.split("Cualquier duda")[0]
        .split("cliente,")[1]
        .strip()
        .replace("VISA ORO PREF. SIN P", "VISA INT. PREF. SIN")
        .replace(
            "56Colones",
            "56 Colones. En caso de dudas, favor llamar al 800-257-0422. Banco Popular",
        )
    )
    if old:
        line = (
            line.removesuffix(" Banco Popular")
            .replace("VISA INT. PREF. SIN", "VS")
            .replace("08/03/2026", "08-03-2026")
            .replace(" Colones.", " CRC.")
        )
    sender = "popularvisa@bancopopularinforma.fi.cr"
    subject = "Transacción Tarjeta Crédito BP"
    [row] = mail(sender, subject, line.replace("1,234.56", "1,234"))
    assert row["amount_raw"] == "1,234" and row["amount"] == "1234.00"
    assert (
        row["status"] == "parsed"
        and row["currency"] == "CRC"
        and row["local_time"] == "2026-03-08T21:04"
    )
    for bad in (
        line + " Reversada",
        line.replace("08-03-2026", "08/03-2026").replace("08/03/2026", "08-03/2026"),
        line.replace("LUNA", "CompraNoAutorizada"),
    ):
        assert mail(sender, subject, bad)[0]["status"] == "needs_review"


def test_card_variant() -> None:
    assert (
        mail(CARD, PURCHASE, BODY.replace("VISA ORO PREF. SIN P", "VISA INT. PREF. SIN"))[0][
            "status"
        ]
        == "parsed"
    )


def test_routing() -> None:
    assert mail("other@example.invalid", PURCHASE, BODY) == []
    for sender, subject in [(NOTICE, PURCHASE), (CARD, "Re: " + PURCHASE)]:
        assert mail(sender, subject, BODY)[0]["status"] == "needs_review"


@pytest.mark.parametrize(
    ("old", "new"),
    [
        ("1,234.56", "1.234"),
        ("1,234.56", "1234567890123"),
        ("1,234.56", "0.00"),
        ("1,234.56", "1,23.56"),
        ("Colones", "Euros"),
        ("08/03", "31/02"),
        ("0427", "10427"),
        ("004321", "04321"),
        ("LUNA", "REEMBOLSO"),
        ("realizada", "rechazada"),
        ("hábil.", "hábil. Reversada"),
    ],
)
def test_bad_card(old: str, new: str) -> None:
    assert mail(CARD, PURCHASE, BODY.replace(old, new))[0]["status"] == "needs_review"


def test_authorization_conflict() -> None:
    assert (
        mail(CARD, PURCHASE, BODY, BODY.replace("123456", "654321"))[0]["reason"]
        == "conflicting_bodies"
    )


IN = "Comprobante transacción SINPE"
OUT = "Comprobante de transacción SINPE"
REF = "0000000000000000000009876"
RECEIVED = f"""Estimado cliente,
Adjunto encontrará su comprobante de Transacción
En caso de duda o consulta por favor comunicarse al 22022020 o al correo electrónico BancaFacilPopularenLinea@bp.fi.cr
Transacción SINPE
Referencia SINPE: {REF}
Número Comprobante: FT12345B6789
Fecha: 03/04/2026 19:37:02
Estado de la Transacción: Aplicada
Canal Origen: PIN Entrante Cuenta Fondos Nacional
Servicio SINPE: Pagos Inmediatos
Nombre Origen: UNO_FICTICIO
Identificación Origen: 00-0000-1111
Iban Origen: CR00**************0123
Nombre Destino: DOS_FICTICIO
Identificación Destino: 00-0000-2222
Iban Destino: CR00**************4567
Monto Enviado: 4,321.50
Moneda: CRC
Descripción: Pago_inventado
Tipo de movimiento: Crédito"""
SENT = f"""Estimado cliente, el Banco Popular le informa que ha transferido un Sinpe Móvil del teléfono 80000012 por un monto de 4,321.50 CRC al teléfono 80000034 de DOS FICTICIO. Referencia {REF}.Fecha y hora 03/04/2026 07:37:02 PM En caso de duda o consulta por favor comunicarse al 2202-2020 o al correo electrónico Popularenlinea@bp.fi.cr
Transacción SINPE
Referencia SINPE: {REF}
Número Comprobante: FT12345B6789
Fecha: 03/04/2026 07:37:02 PM
Estado de la Transacción: Aplicado
Canal Origen: Banca Móvil
Servicio SINPE: Sinpe Móvil
Nombre Origen: UNO FICTICIO
Identificación Origen: 00-0000-1111
Origen de Fondos: 80000012
Nombre Destino: DOS FICTICIO
Identificación Destino: 00-0000-2222
Entidad Destino: 0123-Banco Ficticio
Teléfono Destino: 80000034
Moneda: CRC
Monto Enviado: 4,321.50
Comisión: 00.00
Total debitado: 4,321.50
Descripción: Pago inventado
Tipo de Movimiento: Débito"""


@pytest.mark.parametrize(
    ("subject", "body", "direction", "template"),
    [(IN, RECEIVED, "credit", "popular.sinpe.v1"), (OUT, SENT, "debit", "popular.mobile.v1")],
)
def test_transfer(subject: str, body: str, direction: str, template: str) -> None:
    check(
        mail(NOTICE, subject, body, body),
        direction=direction,
        template=template,
        kind="transfer",
        local_time="2026-04-03T19:37:02",
        currency="CRC",
        amount="4321.50",
        amount_raw="4,321.50",
        reference=REF,
        **(
            {
                "account_last4": "4567",
                "counterparty_account_last4": "0123",
                "source": {"name": "UNO_FICTICIO", "account_last4": "0123"},
                "destination": {"name": "DOS_FICTICIO", "account_last4": "4567"},
                "concept": "Pago_inventado",
            }
            if subject == IN
            else {
                "source": {"name": "UNO FICTICIO"},
                "destination": {"name": "DOS FICTICIO"},
                "concept": "Pago inventado",
            }
        ),
    )


@pytest.mark.parametrize(("subject", "body"), [(IN, RECEIVED), (OUT, SENT)])
def test_invalid_transfer(subject: str, body: str) -> None:
    for bad in [
        body.replace("Aplicad", "No aplicad"),
        body.replace("Pago", "Reversado"),
        body.replace(REF, REF[:-1]),
        body.replace("03/04", "31/04"),
        body + body,
        body.replace("4,321.50", "0.00"),
        body.replace("CRC", "EUR"),
        body.replace("Crédito", "Débito")
        if subject == IN
        else body.replace("Débito", "Crédito"),
    ]:
        (row,) = mail(NOTICE, subject, bad)
        assert row["status"] == "needs_review" and "amount" not in row
    assert (
        mail(NOTICE, subject, body, body.replace("1111", "3333"))[0]["reason"]
        == "conflicting_bodies"
    )
    assert mail(NOTICE, OUT if subject == IN else IN, body)[0]["status"] == "needs_review"


@pytest.mark.parametrize(
    ("old", "new"),
    [
        (REF, "1" + REF[1:]),
        ("PM", "AM"),
        ("4,321.50", "4,320.50"),
        ("CRC", "USD"),
        ("80000012", "80000013"),
        ("80000034", "80000035"),
        ("DOS", "TRES"),
        ("00.00", "10.00"),
        ("Total debitado: 4", "Total debitado: 5"),
    ],
)
def test_conflicting_summary(old: str, new: str) -> None:
    assert mail(NOTICE, OUT, SENT.replace(old, new, 1))[0]["status"] == "needs_review"


@pytest.mark.parametrize(
    ("sender", "subject", "body"),
    [
        (
            "BPSinpe@bpdc.fi.cr",
            "Banco Popular Informa",
            "usted ha enviado un débito en tiempo real (DTR)",
        ),
        (
            "bancamovil@bpdc.fi.cr",
            "Banca Móvil / Notificación transferencia SINPE",
            "En el adjunto encontrará el comprobante de la transferencia SINPE realizada.",
        ),
    ],
)
def test_review_only(sender: str, subject: str, body: str) -> None:
    (row,) = mail(sender, subject, body)
    assert row["status"] == "needs_review" and row["template"] == "popular.review.v1"


@pytest.mark.parametrize(
    "sender", ["popularvisa@bancopopularinforma.fi.cr", "popularvisa@bancopopular.fi.cr"]
)
def test_visa_sender(sender: str) -> None:
    assert mail(sender, "Transacción Tarjeta Crédito BP", BODY)[0]["status"] == "parsed"
    assert mail(sender, PURCHASE, BODY)[0]["status"] == "needs_review"


ACCOUNT = "Notificacion de Transaccion BPDC"
ALERT = f"""Estimado (a) PERSONA INVENTADA: El Banco Popular le informa que se le acredito a su cuenta ******1234,
un monto de 7654.32 en moneda CRC a las 09:14 del dia 24 FEB 2026, codigo de transaccion {REF}.
Cualquier consulta o duda sobre la transaccion, escribanos a popularenlinea@bp.fi.cr o bien comuniquese al telefono 2202-2020. Gracias por utilizar los productos y/o servicios del Banco Popular."""


@pytest.mark.parametrize(
    ("action", "direction"), [("acredito a", "credit"), ("debito de", "debit")]
)
def test_account(action: str, direction: str) -> None:
    body = ALERT.replace("acredito a", action)
    check(
        mail(NOTICE, ACCOUNT, body, body),
        direction=direction,
        template="popular.account.v1",
        kind="account_movement",
        local_time="2026-02-24T09:14",
        reference=REF,
        amount="7654.32",
        amount_raw="7654.32",
        currency="CRC",
        account_last4="1234",
    )
    assert (
        mail(NOTICE, ACCOUNT, body, body.replace("PERSONA", "OTRA"))[0]["reason"]
        == "conflicting_bodies"
    )


@pytest.mark.parametrize(
    ("old", "new"),
    [
        ("acredito", "acreditara"),
        ("1234", "123"),
        ("24 FEB", "30 FEB"),
        (REF, REF[:-1]),
        ("09:14", "24:14"),
        ("CRC", "EUR"),
        ("7654.32", "0.00"),
    ],
)
def test_invalid_account(old: str, new: str) -> None:
    assert mail(NOTICE, ACCOUNT, ALERT.replace(old, new))[0]["status"] == "needs_review"


def test_ft_reference_debit() -> None:
    from jsonschema import Draft202012Validator

    from bancartero.schema import schema

    ref = "FT12345ABCDE"
    body = ALERT.replace("acredito a", "debito de").replace(REF, ref)
    [row] = mail(NOTICE, ACCOUNT, body)
    assert row["status"] == "parsed" and row["direction"] == "debit"
    assert row["reference"] == ref and row["amount"] == "7654.32"
    validator = Draft202012Validator(schema())
    validator.validate(row)
    assert not validator.is_valid({**row, "direction": "credit"})
    assert not validator.is_valid({**row, "currency": "USD"})
    for bad in (ref[:-1], ref + "A", "FT1234XABCDE"):
        assert mail(NOTICE, ACCOUNT, body.replace(ref, bad))[0]["status"] == "needs_review"
        assert not validator.is_valid({**row, "reference": bad})
    for old, new in (("debito de", "acredito a"), ("CRC", "USD")):
        assert mail(NOTICE, ACCOUNT, body.replace(old, new))[0]["status"] == "needs_review"


def test_short_account_footer() -> None:
    body = ALERT.replace("acredito a", "debito de").replace(
        "escribanos a popularenlinea@bp.fi.cr o bien ", ""
    )
    assert mail(NOTICE, ACCOUNT, body)[0]["direction"] == "debit"


def test_amount_formats() -> None:
    [card] = mail(CARD, PURCHASE, BODY.replace("1,234.56", "1.234,56"))
    assert card["amount_raw"] == "1.234,56" and card["amount"] == "1234.56"
    [account] = mail(NOTICE, ACCOUNT, ALERT.replace("7654.32", "7654"))
    assert account["amount_raw"] == "7654" and account["amount"] == "7654.00"
    [credit] = mail(NOTICE, IN, RECEIVED.replace("4,321.50", "4\u202f321,5"))
    assert credit["amount_raw"] == "4\u202f321,5" and credit["amount"] == "4321.50"


def test_mobile_amount_agreement() -> None:
    body = (
        SENT.replace("4,321.50", "4\xa0321,5", 1)
        .replace("4,321.50", "4321.50", 1)
        .replace("00.00", "0,0")
    )
    [row] = mail(NOTICE, OUT, body)
    assert row["amount_raw"] == "4\xa0321,5" and row["amount"] == "4321.50"
    for bad in (body.replace("4321.50", "4321.51"), body.replace("0,0", "0,1")):
        assert mail(NOTICE, OUT, bad)[0]["status"] == "needs_review"
