"""Interpret Gmail's delivery trace, not independent signature verification."""

import re

from .banks import routes

_ENCRYPTED_PREFIX = (
    "delivered-to",
    "received",
    "x-forwarded-encrypted",
    "x-received",
    "arc-seal",
    "arc-message-signature",
    "arc-authentication-results",
    "return-path",
)
_PREFIX = (set(_ENCRYPTED_PREFIX) - {"received"}) | {"x-google-smtp-source"}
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


def _aligned(results: str, sender: str) -> bool:
    local, domain = sender.split("@")
    host, *methods = results.split("; ")
    if host.lower() != "mx.google.com":
        return False
    flags = re.ASCII | re.IGNORECASE
    expected = re.escape(domain)
    label = r"[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?"
    signature = (
        rf"dkim=pass header\.i=@({label}(?:\.{label})+)"
        r'(?: header\.s=[\w-]+(?:\.[\w-]+)* header\.b=("?)([a-z0-9+/]+={0,2})\2)?'
    )
    patterns = {
        "dmarc": rf"dmarc=pass (?:\(p=\w+ sp=\w+ dis=\w+\) )?header\.from={expected}",
        # Only the local part of each repeated address is case-sensitive.
        "spf": (
            r"spf=pass smtp\.mailfrom=[\w.+@-]+"
            r"|spf=pass \(google\.com: domain of ([\w.+-]+)@([\w.-]+) "
            r"designates [a-f0-9:.]+(?: as permitted sender)?\) smtp\.mailfrom=(?-i:\1)@\2"
            r"|spf=pass \(google\.com: domain of ([\w.+=-]+)@([\w.-]+) "
            r'designates [a-f0-9:.]+ as permitted sender\) smtp\.mailfrom="(?-i:\3)@\4"'
        ),
    }
    # Gmail can lowercase its explanatory comment for the registered From address.
    if local.isalnum():
        address = re.escape(sender)
        patterns["spf"] += (
            rf"|spf=pass \(google\.com: domain of (?-i:{address}) "
            rf"designates [a-f0-9:.]+ as permitted sender\) smtp\.mailfrom={address}"
        )
    signers = set()
    fragments = set()
    for method in methods:
        if match := re.fullmatch(signature, method, flags):
            signer = match[1].lower()
            if len(signer) > 253 or signer in signers:
                return False
            signers.add(signer)
            if match[3]:
                fragments.add(match[3])
            continue
        key = method.partition("=")[0].lower()
        if key not in patterns or not re.fullmatch(patterns.pop(key), method, flags):
            return False
    # Extra signatures never substitute for the bank's own exact-domain pass.
    if len(signers) > 1 and (len(fragments) != len(signers) or "spf" in patterns):
        return False
    return domain in signers and "dmarc" not in patterns


def _gmail(fields: list[tuple[str, str]], sender: str) -> bool:
    if any(re.search(r"(?i)authentication-results *:", value) for _, value in fields):
        return False
    # Stop at the first external hop; never search earlier deliveries for a pass.
    trace = iter(fields)
    for index, (name, value) in enumerate(trace):
        if name in _PREFIX:
            continue
        if name != "received":
            return False
        if _INTERNAL.fullmatch(value):
            continue
        if not _INBOUND.fullmatch(value):
            return False
        prefix = tuple(k for k, _ in fields[:index])
        break
    else:
        return False
    if "x-forwarded-encrypted" in prefix and (
        prefix != _ENCRYPTED_PREFIX or not re.fullmatch(r"[!-~][ -~]*", fields[2][1])
    ):
        return False
    name, results = next(trace, ("", ""))
    if name == "received-spf":
        if results.partition(" ")[0] != "pass":
            return False
        name, results = next(trace, ("", ""))
    return (
        name == "authentication-results"
        and not any(k == name for k, _ in trace)
        and _aligned(results, sender)
    )


def assess(header: bytes) -> tuple[str, str]:
    """Return a registered bank name and hold reason, or two empty strings for other mail."""
    raw = header.decode("ascii", "replace").replace("\r\n", "\n")
    block, _, body = raw.partition("\n\n")
    fields: list[tuple[str, str]] = []
    invalid = bool(body or "\r" in block)
    for line in re.split(r"\n(?![ \t])", block.removesuffix("\n")):
        key, colon, value = line.partition(":")
        if not colon or not re.fullmatch(r"[!-9;-~]+", key):
            invalid = True
        key = key.strip().lower()
        if key != "authentication-results":
            value = value.lower()
        fields.append((key, re.sub(r"[ \t\n]+", " ", value).strip(" ")))

    registry, domains = routes()
    senders = [v for k, v in fields if k == "from"]
    for value in senders:
        match = _FROM.fullmatch(value)
        if not match:
            # A malformed list may identify a bank for review, never for acceptance.
            for token in re.split(r'[ ,:;<>"()]', value):
                if token in registry:
                    return registry[token].name, "invalid_headers"
            continue
        sender = match[1] or match[2]
        if sender in registry:
            bank = registry[sender].name
            if invalid or len(senders) != 1 or re.search(r"[\x00-\x1f\x7f]", value):
                return bank, "invalid_headers"
            if not _gmail(fields, sender):
                return bank, "unverified_sender"
            return bank, ""
        domain = sender.partition("@")[2]
        if len(senders) == 1 and domain in domains:
            return domains[domain].name, "invalid_headers" if invalid else "unknown_sender"
    return "", ""
