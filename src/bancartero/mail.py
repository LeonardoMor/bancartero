import base64
import quopri
import re
from collections.abc import Iterator
from email import policy
from email.message import EmailMessage, MIMEPart
from email.parser import BytesParser
from html.parser import HTMLParser

from .money import compact

MAX_BYTES = 1_048_576


class HTMLText(str):
    # Keep the flat text for existing parsers and a cell-aware view for tables.
    cell_lines: list[str]


class _HTML(HTMLParser):
    def __init__(self) -> None:
        super().__init__()
        self.chunks: list[str] = []
        self.hidden = False

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        if tag in {"script", "style"}:
            self.hidden = True
        elif tag in {"tr", "br", "p", "div"}:
            self.chunks.append("\n")
        elif tag in {"td", "th"}:
            self.chunks.append("\t")

    def handle_endtag(self, tag: str) -> None:
        if tag in {"script", "style"}:
            self.hidden = False
        elif tag in {"tr", "p", "div"}:
            self.chunks.append("\n")

    def handle_data(self, data: str) -> None:
        if not self.hidden:
            # Keep layout breaks distinct from a valid single grouping space in compact().
            self.chunks.append(re.sub(r"[\r\n\t]+", "  ", data))


def _decode(part: MIMEPart) -> str:
    charset = part.get_content_charset("us-ascii")
    if charset not in {"utf-8", "utf8", "us-ascii", "ascii", "iso-8859-1", "windows-1252"}:
        raise ValueError
    encoding = str(part.get("Content-Transfer-Encoding", "8bit")).lower().strip()
    if encoding in {"base64", "quoted-printable"}:
        payload = str(part.get_payload()).encode("ascii")
        if encoding == "base64":
            data = base64.b64decode(re.sub(rb"[ \t\r\n]", b"", payload), validate=True)
        else:
            if re.search(rb"=(?![\da-fA-F]{2}|\r?\n)", payload):
                raise ValueError
            data = quopri.decodestring(payload)
    elif encoding in {"7bit", "8bit"}:
        decoded = part.get_payload(decode=True)
        if not isinstance(decoded, bytes) or (encoding == "7bit" and not decoded.isascii()):
            raise ValueError
        data = decoded
    else:
        raise ValueError
    text = data.decode(charset)
    if "\x00" in text:
        raise ValueError
    return text


def html_text(text: str) -> HTMLText:
    html = _HTML()
    html.feed(text)
    html.close()
    lines = "".join(html.chunks).splitlines()
    result = HTMLText("\n".join(compact(line) for line in lines if line.strip()))
    result.cell_lines = lines
    return result


def _extract(part: MIMEPart, depth: int = 0) -> Iterator[str]:
    if depth > 8:
        raise ValueError
    for name in ("Content-Type", "Content-Transfer-Encoding", "Content-Disposition"):
        headers = part.get_all(name, [])
        if len(headers) > 1 or any(header.defects for header in headers):
            raise ValueError
    kind = part.get_content_type()
    if part.is_attachment() or part.get_filename() is not None or kind.startswith("message/"):
        return
    if part.is_multipart():
        for child in part.iter_parts():
            yield from _extract(child, depth + 1)
    elif kind in {"text/plain", "text/html"}:
        text = _decode(part)
        if kind == "text/html":
            text = html_text(text)
        if not text.strip():
            raise ValueError
        yield text


def bodies(raw: bytes) -> list[str]:
    if not raw or len(raw) > MAX_BYTES:
        raise ValueError("invalid mail")
    count = 0

    def factory(*, policy: policy.EmailPolicy[EmailMessage] = policy.strict) -> EmailMessage:
        nonlocal count
        count += 1
        if count > 64:
            raise ValueError
        return EmailMessage(policy=policy)

    try:
        message = BytesParser(_class=factory, policy=policy.strict).parsebytes(raw)
        result = list(_extract(message))
    except Exception:  # noqa: BLE001
        # Drop parser exceptions and their context: they may contain private input.
        result = []
    if not result:
        raise ValueError("invalid mail")
    return result
