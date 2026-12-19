"""Strict fields shared by the Banco Popular fixture layouts."""

import re
from datetime import datetime
from hashlib import sha256

from bancartero.money import canonical

NOTICES = frozenset({"bpnotifica@bpdc.fi.cr"})
DATE = r"[0-9]{2}/[0-9]{2}/[0-9]{4}"
_UNSAFE = re.compile(
    r"no\s*autoriz|no\s*aprobad|pago de tarjeta|rechaz|declin|deneg|revers|revert|extorn|contracargo|anul|cancel|devuelt|devol|"
    r"reembols|pendiente|fallid|negad|diferid|programad|agendad|futur|suspend|aplicar|"
    r"acreditar|procesar|ma[ñn]ana|en proceso|reintegro|refund|retiro|fall[oó]|en espera|"
    r"\b(?:no|sin|nunca|jam[aá]s|monto|referencia|estado|aplicad[oa]|cr[eé]dito|d[eé]bito|"
    r"crc|usd|eur|colones|d[oó]lares)\b|[₡$€]|[0-9][.,][0-9]",
    re.IGNORECASE,
)


def fields(line: str, pattern: re.Pattern[str], fmt: str) -> list[dict[str, str]]:
    review = [{"status": "needs_review", "reason": "invalid_transaction"}]
    m = pattern.fullmatch(line)
    if not m:
        return review
    for key, value in m.groupdict().items():
        if key in {
            "name",
            "merchant",
            "origin",
            "destination",
            "entity",
            "description",
        } and _UNSAFE.search(value.replace("_", " ")):
            return review
    try:
        amount = canonical(m["amount"], grouping=",", limit=12)
        if "sent" in pattern.groupindex and any(
            canonical(m[key], grouping=",", limit=12) != amount for key in ("sent", "total")
        ):
            return review
        stamp = datetime.strptime(m["time"], fmt)
    except ValueError:
        return review
    row = {
        "status": "parsed",
        "amount": amount,
        "amount_raw": m["amount"],
        "currency": m["currency"],
        "reference": m["reference"],
        "local_time": stamp.isoformat(timespec="seconds" if "%S" in fmt else "minutes"),
        "_evidence": sha256(line.encode()).hexdigest(),
    }
    if "merchant" in pattern.groupindex:
        merchant = m["merchant"]
        if not any(c.isalpha() for c in merchant) or sum(c.isdigit() for c in merchant) >= 13:
            return review
        row.update(
            merchant=merchant,
            instrument_last4=m["suffix"],
            currency="CRC" if m["currency"] in ("Colones", "CRC") else "USD",
        )
    elif "account" in pattern.groupindex:
        row["account_last4"] = m["account"]
    if "origin" in pattern.groupindex:
        row.update(
            _source_name=m["origin"],
            _destination_name=m["destination"],
            _concept=m["description"],
        )
        if "counterparty" in pattern.groupindex:
            row["counterparty_account_last4"] = m["counterparty"]
    if "action" in pattern.groupindex:
        row["direction"] = "credit" if m["action"] == "acredito a" else "debit"
    return [row]
