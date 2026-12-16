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
        auth.replace(b"@mandrillapp.com", b"@bad..invalid"),
    ):
        assert assess(MX + invalid + sender) == ("MultiMoney", "unverified_sender")


def test_gmail_second_signature() -> None:
    assert assess(MX + DUAL + FROM) == ("BAC", "")


@pytest.mark.parametrize("suffix", [b"", b" as permitted sender"])
def test_unquoted_spf_explanation(suffix: bytes) -> None:
    auth = DUAL.replace(b"192.0.2.1)", b"192.0.2.1" + suffix + b")")
    assert assess(MX + auth + FROM) == ("BAC", "")
    wrong = auth.replace(b"domain of bounce@", b"domain of other@")
    assert assess(MX + wrong + FROM) == ("BAC", "unverified_sender")


@pytest.mark.parametrize("quote", [b"", b'"'])
def test_spf_local_part_is_case_sensitive(quote: bytes) -> None:
    auth = DUAL.upper().replace(b"192.0.2.1)", b"192.0.2.1 as permitted sender)")
    envelope = quote + b"BOUNCE@example.invalid" + quote
    auth = auth.replace(b"MAILFROM=BOUNCE@EXAMPLE.INVALID", b"MAILFROM=" + envelope)
    assert assess(MX + auth + FROM) == ("BAC", "")
    wrong = auth.replace(b"BOUNCE@example.invalid", b"bounce@example.invalid")
    assert assess(MX + wrong + FROM) == ("BAC", "unverified_sender")


def test_dkim_fragment_not_domain_is_case_sensitive() -> None:
    auth = DUAL.replace(b"efgh", b"Abcd")
    assert assess(MX + auth + FROM) == ("BAC", "")
    duplicate = auth.replace(b"amazonses.com", b"BACCredomatic.cr")
    assert assess(MX + duplicate + FROM) == ("BAC", "unverified_sender")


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
        DUAL.replace(b"@amazonses.com", b"@-bad.invalid"),
        DUAL.replace(b"@amazonses.com", b"@bad-.invalid"),
        DUAL.replace(b"@amazonses.com", b"@" + b"a" * 64 + b".invalid"),
        DUAL.replace(b"@amazonses.com", b"@" + b"abcd." * 51 + b"invalid"),
        DUAL.replace(SECOND, SECOND + SECOND.replace(b"efgh", b"ijkl")),
        DUAL.replace(b"@baccredomatic.cr", b"@baccredomatic.cr.invalid"),
        DUAL.replace(b"header.from=baccredomatic.cr", b"header.from=amazonses.com"),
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


@pytest.mark.parametrize("first", [True, False])
@pytest.mark.parametrize("provider", [b"amazonses.com", b"relay.mail.example.invalid"])
def test_provider_independent_cosignature(first: bool, provider: bytes) -> None:
    pos = b" dkim=" if first else b" spf="
    auth = AUTH.replace(b"baccredomatic.cr", b"davivienda.cr")
    relay = SECOND.replace(b"amazonses.com", provider)
    sender = b"From: Example <bancavirtual@davivienda.cr>\r\n"
    dual = auth.replace(pos, relay + pos)
    assert assess(MX + dual + sender) == ("Davivienda", "")
    for bad in (
        dual.replace(b"@davivienda.cr", b"@other.invalid"),
        dual.replace(b"@davivienda.cr", b"@sub.davivienda.cr"),
        dual.replace(relay, relay.replace(b"pass", b"fail")),
        dual.replace(b"dmarc=pass", b"dmarc=fail"),
    ):
        assert assess(MX + bad + sender) == ("Davivienda", "unverified_sender")


def test_multiple_distinct_cosignatures() -> None:
    extra = SECOND.replace(b"amazonses.com", b"other.invalid").replace(b"efgh", b"ijkl")
    auth = DUAL.replace(SECOND, SECOND + extra)
    assert assess(MX + auth + FROM) == ("BAC", "")
    assert assess(MX + auth.replace(b"ijkl", b"efgh") + FROM) == ("BAC", "unverified_sender")


def test_gmail_lowercase_comment_for_registered_untagged_sender() -> None:
    auth = AUTH.replace(
        b"domain of bounce@example.invalid", b"domain of " + SENDER.lower()
    ).replace(
        b"192.0.2.1) smtp.mailfrom=bounce@example.invalid",
        b"192.0.2.1 as permitted sender) smtp.mailfrom=" + SENDER,
    )
    assert assess(MX + auth + FROM) == ("BAC", "")
    for bad in (
        auth.replace(b"domain of notificacion", b"domain of NotiFicacion"),
        auth.replace(b"BAC@", b"BAC+tag@").replace(b"bac@", b"bac+tag@"),
        auth.replace(b"BAC@", b"OTHER@").replace(b"bac@", b"other@"),
    ):
        assert assess(MX + bad + FROM) == ("BAC", "unverified_sender")
