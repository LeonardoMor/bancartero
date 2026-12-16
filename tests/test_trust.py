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
