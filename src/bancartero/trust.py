"""Interpret Gmail's delivery trace, not independent signature verification."""

import re

from .banks import discover

_PREFIX = {
    "delivered-to",
    "x-google-smtp-source",
    "x-received",
    "arc-seal",
    "arc-message-signature",
    "arc-authentication-results",
    "return-path",
}
_DATE = (
    r"; (?:mon|tue|wed|thu|fri|sat|sun), \d\d? [a-z]{3} \d{4} "
    r"\d\d:\d\d:\d\d [+-]\d{4}(?: \([a-z]{2,5}\))?"
)
_INTERNAL = re.compile(r"by 2002:[a-f0-9:]+ with smtp id [\w.-]+" + _DATE, re.ASCII)
_INBOUND = re.compile(
    r"from [a-z0-9.-]+ (?:\([a-z0-9.:\[\] -]+\) )?by mx\.google\.com "
    r"with e?smtps? id [\w.-]+(?: for <[^<> ]+>)?"
    r"(?: \(version=tls[\d_.]+ cipher=[\w-]+ bits=\d+/\d+\))?" + _DATE,
    re.ASCII,
)
_ADDRESS = r"[a-z0-9_.+-]+@[a-z0-9.-]+"
_FROM = re.compile(rf'(?:"[^"\\]*"|[a-z0-9_ =?+/-]*) ?<({_ADDRESS})>|({_ADDRESS})')


def _aligned(results: str, domain: str) -> bool:
    host, *methods = results.split("; ")
    if host != "mx.google.com":
        return False
    expected = re.escape(domain)
    patterns = {
        "dkim": rf"dkim=pass header\.i=@{expected}"
        r'(?: header\.s=[\w.-]+ header\.b=(?:[a-z0-9+/=]+|"[a-z0-9+/=]+"))?',
        "dmarc": rf"dmarc=pass (?:\(p=\w+ sp=\w+ dis=\w+\) )?header\.from={expected}",
        "spf": r"spf=pass (?:\(google\.com: [^()=;]+\) )?smtp\.mailfrom=[\w.+@-]+",
    }
    for method in methods:
        pattern = patterns.pop(method.partition("=")[0], None)
        if not pattern or not re.fullmatch(pattern, method, re.ASCII):
            return False
    return "dkim" not in patterns and "dmarc" not in patterns


def _gmail(fields: list[tuple[str, str]], domain: str) -> bool:
    if any(re.search(r"authentication-results *:", value) for _, value in fields):
        return False
    # Stop at the first external hop; never search earlier deliveries for a pass.
    trace = iter(fields)
    for name, value in trace:
        if name in _PREFIX:
            continue
        if name != "received":
            return False
        if _INTERNAL.fullmatch(value):
            continue
        if not _INBOUND.fullmatch(value):
            return False
        break
    else:
        return False
    name, results = next(trace, ("", ""))
    if name == "received-spf":
        name, results = next(trace, ("", ""))
    return (
        name == "authentication-results"
        and not any(k == name for k, _ in trace)
        and _aligned(results, domain)
    )


def assess(header: bytes) -> tuple[str, str]:
    """Return a registered bank name and hold reason, or two empty strings for other mail."""
    raw = header.decode("ascii", "replace").replace("\r\n", "\n").lower()
    block, _, body = raw.partition("\n\n")
    fields: list[tuple[str, str]] = []
    invalid = bool(body or "\r" in block)
    for line in re.split(r"\n(?![ \t])", block.removesuffix("\n")):
        key, colon, value = line.partition(":")
        if not colon or not re.fullmatch(r"[!-9;-~]+", key):
            invalid = True
        fields.append((key.strip(), re.sub(r"[ \t\n]+", " ", value).strip(" ")))

    registry = {sender: bank.name for bank in discover() for sender in bank.senders}
    senders = [v for k, v in fields if k == "from"]
    for value in senders:
        match = _FROM.fullmatch(value)
        if not match:
            # A malformed list may identify a bank for review, never for acceptance.
            for token in re.split(r'[ ,:;<>"()]', value):
                if token in registry:
                    return registry[token], "invalid_headers"
            continue
        sender = match[1] or match[2]
        if sender in registry:
            bank = registry[sender]
            if invalid or len(senders) != 1 or re.search(r"[\x00-\x1f\x7f]", value):
                return bank, "invalid_headers"
            if not _gmail(fields, sender.split("@")[1]):
                return bank, "unverified_sender"
            return bank, ""
    return "", ""
