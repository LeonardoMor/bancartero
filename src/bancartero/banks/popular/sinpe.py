# Based on https://github.com/jbrown230/Movo/blob/4352efcd7063722c6ae268f5d2318bd62d28ec61/web/src/domain/emailParser/templates/popularSinpe.js
import re

from bancartero.banks import Template
from bancartero.money import NUMBER, compact

from .common import DATE, NOTICES, fields

_RECEIVED = re.compile(
    r"Estimado cliente, Adjunto encontrará su comprobante de Transacción "
    r"En caso de duda o consulta por favor comunicarse al 22022020 o al correo electrónico "
    r"BancaFacilPopularenLinea@bp\.fi\.cr Transacción SINPE Referencia SINPE: "
    r"(?P<reference>[0-9]{25}) Número Comprobante: FT[A-Z0-9]{10} "
    rf"Fecha: (?P<time>{DATE} [0-9]{{2}}:[0-9]{{2}}:[0-9]{{2}}) "
    r"Estado de la Transacción: Aplicada Canal Origen: PIN Entrante Cuenta Fondos Nacional "
    r"Servicio SINPE: Pagos Inmediatos Nombre Origen: (?P<origin>[^:@]{1,100}) "
    r"Identificación Origen: [0-9-]{9,20} Iban Origen: CR[0-9]{2}\*{14}(?P<counterparty>[0-9]{4}) "
    r"Nombre Destino: (?P<destination>[^:@]{1,100}) Identificación Destino: [0-9-]{9,20} "
    r"Iban Destino: CR[0-9]{2}\*{14}(?P<account>[0-9]{4}) "
    rf"Monto Enviado: (?P<amount>{NUMBER}) Moneda: (?P<currency>CRC|USD) "
    r"Descripción: (?P<description>[^:@]{1,140}) Tipo de movimiento: Crédito"
)


def parse(text: str) -> list[dict[str, str]]:
    line = compact(text)
    if "Transacción SINPE" not in line:
        return []
    return fields(line, _RECEIVED, "%d/%m/%Y %H:%M:%S")


TEMPLATE = Template(
    id="popular.sinpe.v1",
    parse=parse,
    kind="transfer",
    direction="credit",
    shape="named_accounts",
    subject="Comprobante transacción SINPE",
    senders=NOTICES,
)
