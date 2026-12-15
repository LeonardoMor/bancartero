import pytest

from bancartero.mail import MAX_BYTES, bodies


def test_folded_charset_and_transfer() -> None:
    raw = (
        b"Content-Type: text/plain;\r\n charset=iso-8859-1\r\n"
        b"Content-Transfer-Encoding: quoted-printable\r\n\r\nPa=EDs: Co=\r\nsta Rica"
    )
    assert bodies(raw) == ["País: Costa Rica"]


def test_separate_alternatives_and_ignore_non_body_subtrees() -> None:
    raw = (
        b"Content-Type: multipart/mixed; boundary=x\n\n"
        b"--x\nContent-Type: multipart/alternative; boundary=y\n\n"
        b"--y\nContent-Type: text/html\n\n<style>hidden</style><script>hidden</script>"
        b"<table><tr><th>Monto:</th><td>CRC&nbsp;10</td></tr>\n"
        b"<tr><td>Tipo</td><td>COMPRA</td></tr></table>\n"
        b"--y\nContent-Type: text/plain\nContent-Transfer-Encoding: base64\n\nYWJj\nZA==\n"
        b"--y--\n--x\nContent-Disposition: attachment\n\nignored\n"
        b"--x\nContent-Type: text/plain; name=file.txt\n\nignored\n"
        b"--x\nContent-Type: message/rfc822\n\nSubject: nested\n\nignored\n--x--\n"
    )
    assert bodies(raw) == ["Monto: CRC 10\nTipo COMPRA", "abcd"]


@pytest.mark.parametrize(
    "raw",
    [
        b"",
        b"not mail",
        b"Subject: private\n\n  ",
        b"Subject: private\n\na\x00b",
        b"Content-Type: image/png\n\nprivate",
        b"Content-Type: invalid\n\nprivate",
        b"Content-Type: text/plain\nContent-Type: text/html\n\nprivate",
        b"Content-Type: multipart/mixed; boundary=x\n\n--x\n\nprivate",
        b"Content-Type: text/plain; charset=private\n\nprivate",
        b"Content-Type: text/plain; charset=utf-8\n\nprivate\xff",
        b"Content-Type: text/plain; charset=unicode_escape\n\nprivate",
        b"Content-Transfer-Encoding: private\n\nprivate",
        b"Content-Transfer-Encoding: base64\n\nYWJj!",
        b"Content-Transfer-Encoding: base64\n\nYQ",
        b"Content-Transfer-Encoding: quoted-printable\n\nprivate=XX",
        b"Content-Transfer-Encoding: quoted-printable\n\nprivate=",
    ],
)
def test_invalid_mail_has_only_generic_errors(raw: bytes) -> None:
    with pytest.raises(ValueError, match="^invalid mail$") as exc:
        bodies(raw)
    assert exc.value.__context__ is None


def test_byte_limit_is_inclusive() -> None:
    header = b"Subject: example\n\n"
    payload = b"a" * (MAX_BYTES - len(header))
    assert MAX_BYTES == 1_048_576
    assert bodies(header + payload) == [payload.decode()]
    with pytest.raises(ValueError):
        bodies(header + payload + b"a")


def test_part_limit() -> None:
    raw = b"Content-Type: multipart/mixed; boundary=x\n\n" + b"--x\n\na\n" * 100 + b"--x--"
    with pytest.raises(ValueError):
        bodies(raw)


def test_nesting_limit() -> None:
    raw = b"Subject: inner\n\na"
    for index in range(15):
        tag = str(index).encode()
        raw = (
            b"Content-Type: multipart/mixed; boundary="
            + tag
            + b"\n\n--"
            + tag
            + b"\n"
            + raw
            + b"\n--"
            + tag
            + b"--"
        )
    with pytest.raises(ValueError):
        bodies(raw)


def test_high_bytes_require_eight_bit_when_explicit() -> None:
    raw = b"Content-Type: text/plain; charset=windows-1252\nContent-Transfer-Encoding: "
    assert bodies(raw + b"8bit\n\n\x80") == ["€"]
    with pytest.raises(ValueError):
        bodies(raw + b"7bit\n\n\x80")
