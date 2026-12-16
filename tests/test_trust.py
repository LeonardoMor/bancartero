import pytest

from bancartero.trust import assess

SENDER = b"NotificacionBAC@baccredomatic.cr"
FROM = b"From: Example Bank\r\n <" + SENDER + b">\r\n"
DATE = b"Tue, 15 Dec 2026 10:00:00 -0800 (PST)\r\n"
TOP = (
    b"Delivered-To: reader@example.invalid\r\n"
    b"Received: by 2002:a05:1234::1 with SMTP id fictional; "
    + DATE
    + b"X-Received: by 2002:a05:1234::2 with SMTP id other; "
    + DATE
    + b"Return-Path: <bounce@example.invalid>\r\n"
)
MX = (
    b"Received: from mail.example.invalid (mail.example.invalid. [192.0.2.1])\r\n"
    b" by mx.google.com with ESMTPS id example\r\n"
    b" for <reader@example.invalid>; " + DATE
)
AUTH = (
    b"Authentication-Results: mx.google.com;\r\n"
    b" dkim=pass header.i=@baccredomatic.cr header.s=example header.b=abcd;\r\n"
    b" spf=pass (google.com: domain of bounce@example.invalid designates 192.0.2.1)"
    b" smtp.mailfrom=bounce@example.invalid;\r\n"
    b" dmarc=pass (p=REJECT sp=REJECT dis=NONE) header.from=baccredomatic.cr\r\n"
)
ENCRYPTED = b"X-Forwarded-Encrypted: i=1; fictional@example.invalid\r\n"
GMAIL = TOP.replace(b"X-Received:", ENCRYPTED + b"X-Received:").replace(
    b"Return-Path:",
    b"ARC-Seal: i=1; fictional\r\n"
    b"ARC-Message-Signature: i=1; fictional\r\n"
    b"ARC-Authentication-Results: i=1; mx.google.com; none\r\nReturn-Path:",
)
SECOND = b" dkim=pass header.i=@amazonses.com header.s=relay header.b=efgh;\r\n"
DUAL = AUTH.replace(b" spf=", SECOND + b" spf=")


@pytest.mark.parametrize("first", [True, False])
def test_multimoney_requires_its_own_signature(first: bool) -> None:
    relay = SECOND.replace(b"amazonses.com", b"mandrillapp.com")
    original = AUTH.replace(b"baccredomatic.cr", b"multimoney.com")
    pos = b" dkim=" if first else b" spf="
    auth = original.replace(pos, relay + pos)
    sender = b"From: MultiMoney <multimoneycr@multimoney.com>\r\n"
    assert assess(MX + auth + sender) == ("MultiMoney", "")
    for invalid in (
        auth.replace(b"@multimoney.com", b"@evil.invalid"),
        auth.replace(relay, relay * 2),
        auth.replace(b"@mandrillapp.com", b"@evil.invalid"),
    ):
        assert assess(MX + invalid + sender) == ("MultiMoney", "unverified_sender")


def test_gmail_second_signature() -> None:
    assert assess(MX + DUAL + FROM) == ("BAC", "")


def test_gmail_encrypted_delivery() -> None:
    assert assess(GMAIL + MX + b"Received-SPF: pass\r\n" + DUAL + FROM) == ("BAC", "")


@pytest.mark.parametrize(
    "prefix",
    [
        ENCRYPTED,
        GMAIL.replace(ENCRYPTED, ENCRYPTED * 2),
        GMAIL.replace(ENCRYPTED, b"X-Forwarded-To: reader@example.invalid\r\n"),
        GMAIL.replace(ENCRYPTED, b"Received: from relay.invalid\r\n" + ENCRYPTED),
        GMAIL.replace(ENCRYPTED, b"X-Forwarded-Encrypted:\r\n"),
        GMAIL.replace(ENCRYPTED, b"") + ENCRYPTED,
        GMAIL + b"Return-Path: <other@example.invalid>\r\n",
    ],
)
def test_unsupported_forwarding(prefix: bytes) -> None:
    assert assess(prefix + MX + DUAL + FROM) == ("BAC", "unverified_sender")


@pytest.mark.parametrize(
    "results",
    [
        DUAL.replace(b"@baccredomatic.cr", b"@sub.baccredomatic.cr"),
        DUAL.replace(b"@amazonses.com", b"@baccredomatic.cr"),
        DUAL.replace(b"@amazonses.com", b"@amazonses.com.invalid"),
        DUAL.replace(SECOND, SECOND * 2),
        DUAL.replace(SECOND, SECOND.replace(b"pass", b"fail")),
        DUAL.replace(b" header.s=relay header.b=efgh", b""),
        DUAL.replace(b"efgh", b'"abcd"'),
        DUAL.replace(b"efgh", b"===="),
        DUAL.replace(b" header.s=example header.b=abcd", b""),
        DUAL.replace(b" header.s=relay", b" header.s=.."),
        DUAL.split(b" spf=")[0] + b" dmarc=pass header.from=baccredomatic.cr\r\n",
        b"Received-SPF: fail\r\n" + DUAL,
        DUAL.replace(b"spf=pass", b"spf=fail"),
        DUAL.replace(b"dmarc=pass", b"dmarc=fail"),
        DUAL.replace(b"spf=pass", b"arc=pass; spf=pass"),
    ],
)
def test_invalid_second_signature_or_results(results: bytes) -> None:
    assert assess(MX + results + FROM) == ("BAC", "unverified_sender")


def test_domain_is_not_sender_authorization() -> None:
    for domain, bank in [(b"baccredomatic.cr", "BAC"), (b"davivienda.cr", "Davivienda")]:
        headers = (MX + AUTH + FROM.replace(SENDER, b"new@baccredomatic.cr")).replace(
            b"baccredomatic.cr", domain
        )
        assert assess(headers) == (bank, "unknown_sender")
    assert assess(FROM.replace(SENDER, b"new@sub.baccredomatic.cr")) == ("", "")


def test_gmail_delivery() -> None:
    assert assess(TOP + MX + b"Received-SPF: pass\r\n" + AUTH + FROM + b"\r\n") == ("BAC", "")


@pytest.mark.parametrize(
    "sender", [b'"' + SENDER + b'" <other@example.invalid>', SENDER + b".evil"]
)
def test_unrelated(sender: bytes) -> None:
    assert assess(MX + AUTH + b"From: " + sender) == ("", "")


@pytest.mark.parametrize(
    "sender",
    [
        FROM + FROM,
        b"From: other@example.invalid\r\n" + FROM,
        b"From: other@example.invalid, " + SENDER,
        b"From: other@example.invalid, <" + SENDER + b">",
        b"From: group: " + SENDER + b";",
        b"From: <" + SENDER + b"> garbage",
        b'From: "bad <' + SENDER + b">",
        b"From: " + SENDER + b"\r\nBad field",
        FROM + b"From : other@example.invalid",
        FROM + b"\r\nFrom: evil@example.invalid",
    ],
)
def test_ambiguous_known_sender(sender: bytes) -> None:
    assert assess(MX + AUTH + sender) == ("BAC", "invalid_headers")


@pytest.mark.parametrize(
    "trace",
    [
        b"",
        AUTH,
        MX,
        TOP + AUTH,
        AUTH + MX,
        MX + AUTH * 2,
        MX + AUTH + b"Authentication-Results: other.invalid; dkim=fail\r\n",
        MX + AUTH.replace(b"mx.google.com", b"mx.google.com.invalid"),
        MX + AUTH.replace(b"Authentication-Results", b"ARC-Authentication-Results"),
        MX + b"Subject: forwarded\r\n" + AUTH,
        MX + b"To: reader@example.invalid\r\n" + AUTH,
        b"Received: from fake by other.invalid; now\r\n" + MX + AUTH,
        MX.replace(b"mx.google.com", b"mx.google.com.invalid") + AUTH,
        MX.replace(b"mx.google.com", b"other.invalid (by mx.google.com)") + AUTH,
        MX.replace(DATE, b"garbage\r\n") + AUTH,
        MX + b"Received: by other.invalid; now\r\n" + AUTH,
        MX + AUTH.replace(b"dkim=pass", b"dkim=fail (dkim=pass)"),
        MX + AUTH.replace(b"dkim=pass", b"dkim=fail; dkim=pass"),
        MX + AUTH.replace(b"dkim=pass", b"dkim=pass header.i=@evil.invalid; dkim=pass"),
        MX + AUTH.replace(b"dkim=pass", b"dkim=pass header.i=@evil.invalid"),
        MX + AUTH.replace(b"header.i", b"headerXi"),
        MX + AUTH.replace(b"header.i=@", b"header.i=@sub."),
        MX + AUTH.replace(b"header.from=", b"header.from=evil.invalid header.from="),
        MX + AUTH.replace(b"header.from=", b"header.from=sub."),
        MX + AUTH.replace(b"header.from=", b"headerXfrom="),
        MX + AUTH.replace(b"dmarc=pass", b"dmarc=fail; dmarc=pass"),
        MX + AUTH.replace(b"dmarc=pass", b"(dmarc=pass)"),
        MX + AUTH.replace(b"dmarc=pass", b"dmarc=pass (dkim=pass)"),
        MX + AUTH.replace(b"dmarc=pass", b"dmarc=pass\x0b"),
        MX + AUTH.split(b";\r\n dmarc")[0] + b"\r\n",
    ],
)
def test_untrusted(trace: bytes) -> None:
    assert assess(trace + FROM) == ("BAC", "unverified_sender")


def test_tls_trace_and_bare_address() -> None:
    tls = b" (version=TLS1_3 cipher=TLS_AES_256_GCM_SHA384 bits=256/256)"
    trace = MX.replace(b"; ", tls + b"; ")
    assert assess(trace + AUTH + b"From: " + SENDER) == ("BAC", "")


@pytest.mark.parametrize("prefix", [b"X-Received: hidden", b"Received-SPF: pass"])
def test_folded_second_verdict(prefix: bytes) -> None:
    hidden = prefix + b"\r\n Authentication-Results: mx.google.com; dkim=fail\r\n"
    trace = hidden + MX if prefix.startswith(b"X-") else MX + hidden
    assert assess(trace + AUTH + FROM) == ("BAC", "unverified_sender")


def test_control_character_in_display_name() -> None:
    assert assess(MX + AUTH + FROM.replace(b"Example Bank", b'"Bad\x00"')) == (
        "BAC",
        "invalid_headers",
    )


def test_gmail_quoted_signature_fragment() -> None:
    assert assess(MX + AUTH.replace(b"=abcd", b'="ab/c+123"') + FROM) == ("BAC", "")
