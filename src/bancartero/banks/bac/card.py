"""BAC card purchases."""

# Original: Movo's BAC card parser (MIT; see THIRD_PARTY_NOTICES).
# https://github.com/jbrown230/Movo/blob/4352efcd7063722c6ae268f5d2318bd62d28ec61/web/src/domain/emailParser/templates/bacCard.js

import re
from datetime import datetime, timedelta, timezone
from decimal import Decimal
from unicodedata import normalize

from bancartero.banks import Template

_LABEL = re.compile(
    r"(comercio|ciudad\s+y\s+pa[ií]s|fecha|amex|visa|mastercard|autorizaci[oó]n|"
    r"referencia|tipo\s+de\s+transacci[oó]n|monto|estado)\s*:",
    re.IGNORECASE,
)
_NEGATIVE = re.compile(
    r"\b(?:rechaz|deneg|negad|declin|revers|anul|devolu|reembols|refund|no\s+aprobad|no\s+autoriz)",
    re.IGNORECASE,
)
_HEADING = re.compile(r"\n[ \t]*transacci[oó]n[ \t]+(\w+)[ \t]*\r?\n\s*$", re.IGNORECASE)
_MONTH = {
    name: month
    for month, names in enumerate(
        (
            "jan ene",
            "feb",
            "mar",
            "apr abr",
            "may",
            "jun",
            "jul",
            "aug ago",
            "sep sept set",
            "oct",
            "nov",
            "dec dic",
        ),
        1,
    )
    for name in names.split()
}
_CR = timezone(timedelta(hours=-6))


def _date(value: str) -> str:
    match = re.fullmatch(
        r"(?:([a-z]{3,4})\.? (\d{1,2}),? |(\d{1,2})/(\d{1,2})/)(\d{4}),? "
        r"(\d{1,2}):(\d{2})(?::(\d{2}))?(?: ?([ap])\.? ?m\.?)?",
        value.lower(),
        re.ASCII,
    )
    if not match:
        raise ValueError
    name, day, numeric_day, numeric_month, year, hour, minute, second, period = match.groups()
    month = _MONTH[name] if name else int(numeric_month)
    h = int(hour)
    if period:
        if not 1 <= h <= 12:
            raise ValueError
        h = h % 12 + (12 if period == "p" else 0)
    stamp = datetime(
        int(year), month, int(day or numeric_day), h, int(minute), int(second or 0), tzinfo=_CR
    )
    return stamp.isoformat(timespec="seconds" if second else "minutes")


def _money(value: str) -> tuple[str, str]:
    match = re.fullmatch(
        r"(CRC|USD|₡) *(\d+(?:[.,]\d{1,2})?|\d{1,3}(?:,\d{3})+\.\d{1,2}|"
        r"\d{1,3}(?:\.\d{3})+,\d{1,2})",
        value,
        re.ASCII | re.IGNORECASE,
    )
    if not match:
        raise ValueError
    currency, number = match.groups()
    currency = currency.upper()
    if number.rfind(",") > number.rfind("."):
        number = number.replace(".", "").replace(",", ".")
    amount = Decimal(number.replace(",", ""))
    if amount <= 0:
        raise ValueError
    return "CRC" if currency == "₡" else currency, f"{amount:.2f}"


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
        currency, amount = _money(fields["monto"])
        result = {
            "status": "parsed",
            "merchant": merchant,
            "amount": amount,
            "currency": currency,
            "instrument_last4": card[1],
            "occurred_at": _date(fields["fecha"]),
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
    text = re.sub(r"[\u200b-\u200d\ufeff]", "", normalize("NFC", text))
    parts = _LABEL.split(text)
    blocks: list[dict[str, str]] = [{}]
    review: set[int] = set()
    previous = ""
    for i in range(1, len(parts), 2):
        key = " ".join(parts[i].split()).lower().replace("ó", "o").replace("í", "i")
        if key in {"amex", "visa", "mastercard"}:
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
                    blocks[-1][previous] = " ".join(tail[: heading.start()].split())
                else:
                    review.add(len(blocks) - 1)
            blocks.append({})
        fields = blocks[-1]
        if key in fields:
            fields["duplicate"] = key
        fields[key] = " ".join(parts[i + 1].split())
        previous = key

    markers = {"card", "tipo de transaccion", "monto", "comercio"}
    if not any(len(markers.intersection(block)) >= 3 for block in blocks):
        return []
    if _NEGATIVE.search(parts[0]):
        review.update(range(len(blocks)))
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
