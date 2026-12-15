"""Read one offline message. From is a routing hint, never proof of origin."""

import argparse
import json
import sys
from email import policy
from email.parser import BytesHeaderParser
from email.utils import getaddresses

from .banks import promerica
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
    if len(senders) != 1:
        return []
    sender = senders[0][1].lower()
    if sender == "info@promerica.fi.cr":
        subjects = (
            BytesHeaderParser(policy=policy.default).parsebytes(raw).get_all("Subject", [])
        )
        if subjects != [promerica.SUBJECT]:
            return events(raw, [[]], bank="Promerica")
        return events(raw, [promerica.parse_receipt(text) for text in texts], bank="Promerica")
    if sender not in BAC_SENDERS:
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
