"""BAC card purchases."""

# Original: Movo's BAC card parser (MIT; see THIRD_PARTY_NOTICES).
# https://github.com/jbrown230/Movo/blob/4352efcd7063722c6ae268f5d2318bd62d28ec61/web/src/domain/emailParser/templates/bacCard.js

import re
from unicodedata import normalize

from bancartero.banks import Template
from bancartero.money import compact

from .common import _NEGATIVE, _date, _money

# Flattened table cells can join a card label directly to the purchase time.
_BRAND = r"\b(?:amex|visa|mastercard|master)"
_JOINED_TIME = re.compile(
    r"([0-9]:[0-9]{2}(?:\s*[ap]\.?\s*m)?)(?=(?:amex|visa|mastercard|master)\s*(?::|[*•]{4,}))",
    re.IGNORECASE,
)
_LABEL = re.compile(
    rf"(comercio|ciudad\s+y\s+pa[ií]s|fecha|{_BRAND}|autorizaci[oó]n|"
    r"referencia|tipo\s+de\s+transacci[oó]n|monto|estado)\s*:",
    re.IGNORECASE,
)
# Match the entire known trailer; never discard arbitrary text after the amount.
_FOOTER = re.compile(
    r"¿?Tiene dudas sobre esta transacción\s*\? Puede contactarnos vía WhatsApp "
    r"presionando aquí\s*\. O bien escríbanos al [0-9]{4}-[0-9]{4} agregando la palabra "
    r'[“"]alerta[”"]\. Este comprobante de su transacción hace referencia al artículo '
    r"18 y 19 del reglamento del sistema de tarjetas de pago establecidos por el BCCR\. "
    r"Conozca más de nuestras promociones, productos y servicios ingresando a: "
    r"https://www\.baccredomatic\.com/es-cr "
    r"(?:Comunicado válido únicamente para Costa Rica\. |"
    r"Este comunicado es válido únicamente para el país de Costa Rica\. Seguridad (?:\| )?)"
    r"Políticas de privacidad (?:\| )?Términos y condiciones "
    r"TODOS LOS DERECHOS RESERVADOS\. 20[0-9]{2} © BAC INTERNATIONAL BANK$",
    re.IGNORECASE,
)
_HEADING = re.compile(r"\n[ \t]*transacci[oó]n[ \t]+(\w+)[ \t]*\r?\n\s*$", re.IGNORECASE)


def _purchase(fields: dict[str, str]) -> dict[str, str]:
    if "duplicate" in fields:
        return {"status": "needs_review", "reason": "duplicate_field"}
    try:
        kind = fields["tipo de transaccion"].upper()
        if "estado" in fields:
            kind += " " + fields["estado"].upper()
        if kind.removeprefix("COMPRA ") in {"DENEGADA", "NEGADA", "RECHAZADA", "DECLINADA"}:
            return {"status": "ignored", "reason": "declined"}
        if kind not in {"COMPRA", "COMPRA APROBADA"}:
            raise ValueError
        if "autorizacion" in fields and not re.fullmatch(r"[0-9]+", fields["autorizacion"]):
            raise ValueError
        if any(_NEGATIVE.search(value) for value in fields.values()):
            raise ValueError
        card = re.fullmatch(r"[*•]{4,} *([0-9]{4})", fields["card"])
        merchant = fields["comercio"]
        if (
            not card
            or not merchant
            or re.search(r"[:@]", merchant)
            or sum(c.isdigit() for c in merchant) >= 13
        ):
            raise ValueError
        result = {
            "status": "parsed",
            "merchant": merchant,
            **_money(fields["monto"]),
            "instrument_last4": card[1],
            "occurred_at": _date(fields["fecha"].replace(" ,", ",")),
        }
        if "referencia" in fields:
            ref = fields["referencia"]
            if (
                not re.fullmatch(r"[A-Za-z0-9]+(?:-[A-Za-z0-9]+)*", ref)
                or sum(c.isdigit() for c in ref) >= 13
            ):
                raise ValueError
            result["reference"] = ref
        return result
    except KeyError, ValueError:
        return {"status": "needs_review", "reason": "invalid_purchase"}


def parse_cards(text: str) -> list[dict[str, str]]:
    """Read BAC label/value pairs independent of table cell whitespace."""
    # Repair split words and labels, but never remove a character beside a digit.
    text = re.sub(r"(?<![0-9])[\u200b-\u200d\ufeff]+(?![0-9])", "", normalize("NFC", text))
    text = _JOINED_TIME.sub(r"\1 ", text)
    text = re.sub(_BRAND + r"(?=\s*[*•]{4,})", r"\g<0>:", text, flags=re.IGNORECASE)
    parts = _LABEL.split(text)
    blocks: list[dict[str, str]] = [{}]
    review: set[int] = set()
    previous = ""
    for i in range(1, len(parts), 2):
        key = " ".join(parts[i].split()).lower().replace("ó", "o").replace("í", "i")
        if key in {"amex", "visa", "mastercard", "master"}:
            key = "card"
        # A lone repeated merchant conflicts with the current purchase.
        if (
            key == "comercio"
            and "comercio" in blocks[-1]
            and len(blocks[-1]) > 1
            and i + 2 < len(parts)
            and parts[i + 2].lower() != "comercio"
        ):
            tail = parts[i - 1]
            if _NEGATIVE.search(tail) and not (
                previous in {"estado", "tipo de transaccion"}
                and _purchase(blocks[-1])["status"] == "ignored"
            ):
                review.add(len(blocks))
                # Only a standalone transaction heading clearly belongs to the next block.
                heading = _HEADING.search(tail)
                if heading and _NEGATIVE.match(heading[1]):
                    blocks[-1][previous] = compact(tail[: heading.start()])
                else:
                    review.add(len(blocks) - 1)
            blocks.append({})
        fields = blocks[-1]
        if key in fields:
            fields["duplicate"] = key
        fields[key] = compact(parts[i + 1])
        previous = key

    markers = {"card", "tipo de transaccion", "monto", "comercio"}
    if not any(len(markers.intersection(block)) >= 3 for block in blocks):
        return []
    if _NEGATIVE.search(parts[0]):
        review.update(range(len(blocks)))
    last = blocks[-1]
    if previous == "monto" and (footer := _FOOTER.search(last["monto"])):
        last["monto"] = last["monto"][: footer.start()].rstrip()
        if last.get("referencia") == "":
            del last["referencia"]
    results = [_purchase(block) for block in blocks]
    for i in review:
        if results[i]["status"] == "parsed":
            results[i] = {"status": "needs_review", "reason": "invalid_purchase"}
    return results


TEMPLATE = Template(
    id="bac.card.v1",
    parse=parse_cards,
    kind="card_purchase",
    direction="debit",
    shape="offset_card",
    can_ignore=True,
)
