"""Reconstructed marker sets, not copies of email subjects or bodies."""

from email.message import EmailMessage

import pytest
from jsonschema import Draft202012Validator

from bancartero.banks import discover
from bancartero.parser import parse
from bancartero.schema import schema

TEMPLATES = {t.id: t for bank in discover() for t in bank.templates}


@pytest.mark.parametrize("other", ["3500,00", "4500,00"])
def test_bn_card_receipt(other: str) -> None:
    msg = EmailMessage()
    msg["From"] = "bncontacto@bncr.fi.cr"
    msg["Subject"] = "X X X X"
    labels = "Comprobante pago servicio Tarjeta Fecha Hora Recibo Moneda Monto Pagado"
    # The plain part includes the table markup; layout numbers are not payment data.
    msg.set_content(f'<table border="1"><tr><td>{labels}</td><td>3500,00</td></tr></table>')
    msg.add_alternative(f"<p>{labels} {other}</p>", subtype="html")
    [row] = parse(msg.as_bytes())
    Draft202012Validator(schema()).validate(row)
    assert row["template"] == "bn.payment.v1"
    if other == "3500,00":
        assert row["status"] == "ignored" and row["reason"] == "service_payment_receipt"
    else:
        assert row["status"] == "needs_review" and row["reason"] == "conflicting_bodies"
    assert not row.keys() & {"amount", "currency", "direction", "reference", "_evidence"}


@pytest.mark.parametrize(
    "template,subject,markers,status,reason",
    [
        (
            "bac.login.v1",
            "inicio sesion",
            "inicio de sesion fecha hora contrasena",
            "ignored",
            "login",
        ),
        (
            "promerica.login.v1",
            "Notificación de inicio de sesión",
            (
                "Inicio de sesión se ha realizado exitosamente. Dispositivo: Demo. "
                "Realizado en: Promerica Móvil Fecha/Hora: 02-02-2026 10:00"
            ),
            "ignored",
            "login",
        ),
        (
            "bn.login.v1",
            "bncr inicio sesion banca",
            "sesion fecha hora clave contrasena ip:",
            "ignored",
            "login",
        ),
        (
            "bn.statement.v1",
            "estado cuenta",
            "estado de cuenta adjunto servicio",
            "ignored",
            "statement",
        ),
        (
            "davivienda.login.v1",
            "notificacion ingreso",
            "ingreso seguridad fecha hora clave contrasena ip: referencia",
            "ignored",
            "login",
        ),
        (
            "davivienda.security_change.v1",
            "notificacion cambio autenticacion",
            "autenticacion token fecha hora referencia transaccion",
            "ignored",
            "security_change",
        ),
        (
            "popular.login.v1",
            "ingreso exitoso",
            "banca hora exitosa transaccion",
            "ignored",
            "login",
        ),
        (
            "popular.security_change.v1",
            "cambio contrasena banca movil",
            "cambio de contrasena fecha hora transaccion",
            "ignored",
            "security_change",
        ),
        (
            "multimoney.maintenance.v1",
            "mantenimiento",
            "mantenimiento servicio disponible",
            "needs_review",
            "maintenance",
        ),
        (
            "multimoney.restoration.v1",
            "servicios restablec",
            "servicio disponible referencia",
            "needs_review",
            "restoration",
        ),
        (
            "multimoney.data_update.v1",
            "actualiza datos",
            "actualizacion servicio datos",
            "needs_review",
            "data_update",
        ),
        (
            "bn.payment.v1",
            "X X X X",
            "comprobante servicio fecha hora recibo monto pagado moneda",
            "ignored",
            "service_payment_receipt",
        ),
        (
            "bac.redemption.v1",
            "comprobante redención",
            "redención puntos tarjeta monto fecha referencia",
            "needs_review",
            "redemption_credit_unconfirmed",
        ),
        (
            "multimoney.rate_comparison.v1",
            "dolares",
            "tipo de cambio compra venta otras entidades referencia bccr ₡",
            "needs_review",
            "possible_exchange_activity",
        ),
    ],
)
def test_observed_signatures(
    template: str, subject: str, markers: str, status: str, reason: str
) -> None:
    msg = EmailMessage()
    senders = TEMPLATES[template].senders
    assert senders and len(senders) == 1
    msg["From"] = next(iter(senders))
    msg["Subject"] = subject
    msg.set_content(markers)
    [row] = parse(msg.as_bytes())
    Draft202012Validator(schema()).validate(row)
    assert row["template"] == template
    assert row["status"] == status and row["reason"] == reason
    assert not row.keys() & {"amount", "currency", "direction", "reference", "_evidence"}
