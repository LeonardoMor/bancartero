"""Only direct subpackages of this package are bank registrations."""

import re
from collections.abc import Callable
from dataclasses import dataclass
from importlib import import_module
from pkgutil import iter_modules
from typing import Literal


@dataclass(frozen=True)
class Template:
    id: str
    parse: Callable[[str], list[dict[str, str]]]
    kind: str
    direction: str
    shape: Literal[
        "offset_card",
        "local_receipt",
        "offset_transfer",
        "local_transfer",
        "named_credit",
        "named_accounts",
        "local_service",
        "local_payment",
        "local_cash",
        "local_card",
        "local_card_seconds",
        "card_seconds_ref12",
        "card_minutes_ref12",
        "merchant_seconds",
        "account_seconds_ref25",
        "mobile_transfer",
        "mobile_minutes",
        "account_minutes",
        "notice",
    ]
    subject: str | Callable[[str], bool] | None = None
    can_ignore: bool = False
    senders: frozenset[str] | None = None
    headers_match: Callable[[str, str, dict[str, str]], bool] | None = None
    latin1_subject: bytes | None = None


@dataclass(frozen=True)
class Bank:
    name: str
    senders: frozenset[str]
    templates: tuple[Template, ...]
    domains: frozenset[str] = frozenset()

    @property
    def review_id(self) -> str:
        first = self.templates[0].id
        return first if len(self.templates) == 1 else first.split(".")[0] + ".review.v1"


def discover() -> list[Bank]:
    banks: list[Bank] = []
    senders: set[str] = set()
    ids: set[str] = set()
    for info in sorted(iter_modules(__path__), key=lambda item: item.name):
        if not info.ispkg:
            continue
        bank: Bank = import_module(f"{__name__}.{info.name}").BANK
        if (
            not bank.name.strip()
            or not bank.templates
            or not bank.senders
            or any(b.name == bank.name for b in banks)
        ):
            raise ValueError(f"Invalid or duplicate bank: {info.name}")
        for sender in bank.senders:
            if (
                sender in senders
                or sender != sender.lower()
                or not re.fullmatch(r"[^@\s]+@[^@\s]+", sender)
            ):
                raise ValueError(f"Invalid or duplicate sender: {sender}")
            senders.add(sender)
        for template in bank.templates:
            if template.senders is not None and not (
                template.senders and template.senders <= bank.senders
            ):
                raise ValueError(f"Invalid template senders: {template.id}")
            if template.direction == "from_row" and template.shape not in (
                "offset_transfer",
                "local_transfer",
                "account_minutes",
                "account_seconds_ref25",
            ):
                raise ValueError(f"Invalid row direction: {template.id}")
            if not template.kind.strip() or not template.direction.strip():
                raise ValueError(f"Missing transaction metadata: {template.id}")
            if template.id in ids or not re.fullmatch(
                rf"{re.escape(info.name)}\.(?!review\.)[a-z][a-z0-9_]*\.v[1-9][0-9]*",
                template.id,
            ):
                raise ValueError(f"Invalid or duplicate template: {template.id}")
            ids.add(template.id)
        banks.append(bank)
    owners = {domain: bank for bank in banks for domain in bank.domains}
    for bank in banks:
        hosts = {s.split("@")[1] for s in bank.senders}
        if not bank.domains <= hosts or any(
            owners.get(host, bank) is not bank for host in hosts
        ):
            raise ValueError(f"Invalid or shared domain: {bank.name}")
    return banks


def routes() -> tuple[dict[str, Bank], dict[str, Bank]]:
    banks = discover()
    return (
        {sender: bank for bank in banks for sender in bank.senders},
        {domain: bank for bank in banks for domain in bank.domains},
    )
