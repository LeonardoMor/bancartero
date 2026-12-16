"""Shared BAC date, amount and negative-outcome checks."""

# Original: Movo's BAC card parser (MIT; see THIRD_PARTY_NOTICES).
# https://github.com/jbrown230/Movo/blob/4352efcd7063722c6ae268f5d2318bd62d28ec61/web/src/domain/emailParser/templates/bacCard.js

import re
from datetime import datetime, timedelta, timezone
from decimal import Decimal

_NEGATIVE = re.compile(
    r"\b(?:rechaz|deneg|negad|declin|revers|anul|devolu|reembols|refund|no\s+aprobad|no\s+autoriz)",
    re.IGNORECASE,
)
_FUTURE = (
    r"\b(?:programad|futur|agendad|ma[ñn]ana|diferid|"
    r"(?:pr[oó]ximo|siguiente) d[ií]a h[aá]bil\b|en proceso\b|"
    r"ser[aá]n? (?:aplic|acredit|debit|proces|realiz|ejecut|efectu)ad[ao]s?\b|"
    r"(?:por|se van? a) (?:aplicar|acreditar|debitar|procesar|realizar|ejecutar|efectuar)\b|"
    r"(?:aplicar|acreditar|debitar|procesar|realizar|ejecutar|efectuar)[aá]n?\b)"
)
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
