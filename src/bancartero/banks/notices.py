"""Non-posting layouts identified in authorized bank notices."""

import re
from hashlib import sha256
from unicodedata import combining, normalize

from bancartero.money import compact

from . import Template

# Transaction fields seen in the bank layouts, not general prose about security.
_MONEY = re.compile(r"\b(?:monto|moneda|crc|usd|sinpe|transferencia|debito|credito)\b|[₡$]")


def _plain(text: str) -> str:
    folded = normalize("NFD", text.casefold())
    return " ".join("".join(c for c in folded if not combining(c)).split())


def notice(
    slug: str,
    sender: str,
    reason: str,
    subject: str,
    body: str,
    *,
    can_ignore: bool = False,
    latin1_subject: bool = False,
) -> Template:
    def matches(value: str) -> bool:
        line = _plain(value)
        return (
            not re.match(r"(?:re|fw|fwd|rv)\s*:", line)
            and not _MONEY.search(line)
            and all(word in line for word in subject.split("|"))
        )

    def parse(text: str) -> list[dict[str, str]]:
        line = _plain(text)
        if not all(word in line for word in body.split("|")):
            return []
        # Compare both alternatives privately, including any reference or date.
        evidence = sha256(compact(normalize("NFC", text)).encode()).hexdigest()
        if _MONEY.search(line):
            return [
                {
                    "status": "needs_review",
                    "reason": "possible_financial_activity",
                    "_evidence": evidence,
                }
            ]
        status = "ignored" if can_ignore else "needs_review"
        return [{"status": status, "reason": reason, "_evidence": evidence}]

    return Template(
        id=f"{slug}.{reason}.v1",
        kind="notification",
        direction="none",
        shape="notice",
        can_ignore=can_ignore,
        senders=frozenset({sender}),
        subject=subject if latin1_subject else matches,
        latin1_subject=subject.encode("latin-1") if latin1_subject else None,
        parse=parse,
    )
