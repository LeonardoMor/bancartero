"""Offline Promerica card receipt. Success alone does not imply a debit."""

# Original Bancartero parser, independently written from an observed receipt layout.
# Synthetic example: tests/fixtures/promerica/card.html

import re
from datetime import datetime

_MONTHS: list[str] = [
    "ene",
    "feb",
    "mar",
    "abr",
    "may",
    "jun",
    "jul",
    "ago",
    "sep",
    "oct",
    "nov",
    "dic",
]
_HEADING = "¡Tu transacción fue realizada con éxito!"
_LABELS = (
    "Comercio",
    "Tipo de Comercio",
    "Ciudad/País",
    "Fecha/hora",
    "Número de tarjeta",
    "Número de autorización",
    "Número de referencia",
)


def parse_receipt(text: str) -> list[dict[str, str]]:
    lines = [line.strip() for line in text.splitlines() if line.strip()]
    if lines.count(_HEADING) != 1 or lines.count("Monto") != 1:
        return []
    end = lines.index("Monto")
    start = end - len(_LABELS)
    if start <= lines.index(_HEADING) or end + 1 >= len(lines):
        return []
    outside = lines[: end + 1] + lines[end + 2 :]
    number = r"[0-9]+(?:[., ][0-9]+)*"
    for line in outside:
        match = re.fullmatch(
            rf"(?:[+-]\s*)?(?:([a-z]{{3}})\s*(?::\s*)?(?:[+-]\s*)?{number}"
            rf"|{number}\s*(?::\s*)?([a-z]{{3}}))",
            line.lower(),
        )
        if match and (match[1] or match[2]) not in (*_MONTHS, "tel", "fax"):
            return []
    if re.search(
        r"[0-9][.,][0-9]{2}(?![0-9])"
        r"|(?:\b(?:CRC|USD|EUR)|[₡$€£¥])\s*(?::\s*)?[0-9]"
        r"|[0-9]\s*(?::\s*)?(?:(?:CRC|USD|EUR)\b|[₡$€£¥])",
        "\n".join(outside),
        re.IGNORECASE,
    ):
        return []
    if any(sum(line.startswith(label + " ") for line in lines) != 1 for label in _LABELS):
        return []
    if re.search(
        r"\b(?:rechaz|deneg|negad|declin|revers|anul|devolu|reembols|refund|cancelad|fallid"
        r"|sin\s+[ée]xito|no\s+(?:autoriz|aprobad|realizad|procesad|completad|exitos"
        r"|(?:fue|ha sido|se(?: pudo)?)\s+(?:autoriz|aprob|realiz|proces|complet|exitos)))",
        text,
        re.IGNORECASE,
    ):
        return []
    rows = lines[start:end]
    values = []
    for label, row in zip(_LABELS, rows, strict=True):
        if not row.startswith(label + " "):
            return []
        values.append(row[len(label) + 1 :])
    merchant, category, city, stamp, card, auth, reference = values
    if not (
        re.fullmatch(r"(?:\*{4}-){3}[0-9]{4}", card)
        and re.fullmatch(r"[0-9]{6}", auth)
        and re.fullmatch(r"[0-9]{10}", reference)
    ):
        return []
    if (
        not merchant.isprintable()
        or len(merchant) > 120
        or "@" in merchant
        or sum(c.isdigit() for c in merchant) >= 13
    ):
        return []
    date = re.fullmatch(
        r"([0-9]{2}) ([a-z]{3}) ([0-9]{4}) / ([0-9]{2}):([0-9]{2})", stamp.lower()
    )
    money = re.fullmatch(
        r"CRC: ((?:0|[1-9][0-9]{0,2}(?:,[0-9]{3})*)\.[0-9]{2})", lines[end + 1]
    )
    if not date or not money or money[1] == "0.00":
        return []
    try:
        month = _MONTHS.index(date[2]) + 1
        local = datetime(int(date[3]), month, int(date[1]), int(date[4]), int(date[5]))
    except ValueError:
        return []
    return [
        {
            "status": "needs_review",
            "reason": "unknown_direction",
            "amount": money[1].replace(",", ""),
            "currency": "CRC",
            "merchant": merchant,
            "_category": category,
            "_city": city,
            "_authorization": auth,
            "reference": reference,
            "instrument_last4": card[-4:],
            "local_time": local.isoformat(timespec="minutes"),
        }
    ]
