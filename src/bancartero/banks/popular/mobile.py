# Based on https://github.com/jbrown230/Movo/blob/4352efcd7063722c6ae268f5d2318bd62d28ec61/web/src/domain/emailParser/templates/popularSinpe.js
import re

from bancartero.banks import Template
from bancartero.money import NUMBER, compact

from .common import DATE, NOTICES, fields

_SENT = re.compile(
    r"Estimado cliente, el Banco Popular le informa que ha transferido un Sinpe Móvil "
    rf"del teléfono (?P<source>[0-9]{{8}}) por un monto de (?P<amount>{NUMBER}) "
    r"(?P<currency>CRC) al teléfono (?P<target>[0-9]{8}) de (?P<destination>[^:@]{1,100})\. "
    r"Referencia (?P<reference>[0-9]{25})\.Fecha y hora "
    rf"(?P<time>{DATE} [0-9]{{2}}:[0-9]{{2}}:[0-9]{{2}} [AP]M) "
    r"En caso de duda o consulta por favor comunicarse al 2202-2020 o al correo electrónico "
    r"Popularenlinea@bp\.fi\.cr Transacción SINPE Referencia SINPE: (?P=reference) "
    r"Número Comprobante: FT[A-Z0-9]{10} Fecha: (?P=time) Estado de la Transacción: Aplicado "
    r"Canal Origen: Banca Móvil Servicio SINPE: Sinpe Móvil Nombre Origen: (?P<origin>[^:@]{1,100}) "
    r"Identificación Origen: [0-9-]{9,20} Origen de Fondos: (?P=source) "
    r"Nombre Destino: (?P=destination) Identificación Destino: [0-9-]{9,20} "
    r"Entidad Destino: (?P<entity>[^:@]{1,100}) Teléfono Destino: (?P=target) "
    rf"Moneda: (?P=currency) Monto Enviado: (?P<sent>{NUMBER}) Comisión: 0{{1,2}}(?:[.,]0{{1,2}})? "
    rf"Total debitado: (?P<total>{NUMBER})"
    r" Descripción: (?P<description>[^:@]{1,140}) "
    r"Tipo de Movimiento: Débito"
)


def parse(text: str) -> list[dict[str, str]]:
    line = compact(text)
    if "Transacción SINPE" not in line:
        return []
    return fields(line, _SENT, "%d/%m/%Y %I:%M:%S %p")


TEMPLATE = Template(
    id="popular.mobile.v1",
    parse=parse,
    kind="transfer",
    direction="debit",
    shape="mobile_transfer",
    subject="Comprobante de transacción SINPE",
    senders=NOTICES,
)
