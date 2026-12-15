"""Read one offline message. From is a routing hint, never proof of origin."""

import argparse
import json
import sys
from email.parser import BytesHeaderParser
from email.utils import getaddresses

from .banks.bac import parse_cards
from .events import events
from .mail import MAX_BYTES, bodies

BAC_SENDERS = {
    "notificacionbac@baccredomatic.cr",
    "notificacion@baccredomatic.cr",
    "notificacion@notificacionesbaccr.com",
}


def parse(raw: bytes) -> list[dict[str, str | int]]:
    texts = bodies(raw)
    headers = BytesHeaderParser().parsebytes(raw)
    senders = getaddresses(headers.get_all("From", []))
    if len(senders) != 1 or senders[0][1].lower() not in BAC_SENDERS:
        return []
    return events(raw, [parse_cards(text) for text in texts])


def main() -> int:
    parser = argparse.ArgumentParser(prog="bancartero")
    parser.add_argument("command", choices=["parse"], help="read one MIME message from stdin")
    parser.parse_args()
    try:
        records = parse(sys.stdin.buffer.read(MAX_BYTES + 1))
    except ValueError:
        print("bancartero: invalid or unsupported message", file=sys.stderr)
        return 1
    for record in records:
        print(json.dumps(record, sort_keys=True, allow_nan=False))
    return 0


if __name__ == "__main__":
    sys.exit(main())
