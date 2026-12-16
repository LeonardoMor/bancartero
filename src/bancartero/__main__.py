"""Read one offline message. From is a routing hint, never proof of origin."""

import argparse
import json
import sys
from email import policy
from email.parser import BytesHeaderParser
from email.utils import getaddresses

from .banks import discover
from .events import events
from .mail import MAX_BYTES, bodies
from .schema import schema


def parse(raw: bytes) -> list[dict[str, str | int]]:
    texts = bodies(raw)
    headers = BytesHeaderParser().parsebytes(raw)
    senders = getaddresses(headers.get_all("From", []))
    if len(senders) != 1:
        return []
    sender = senders[0][1].lower()
    bank = next((b for b in discover() if sender in b.senders), None)
    if bank is None:
        return []
    subjects = BytesHeaderParser(policy=policy.default).parsebytes(raw).get_all("Subject", [])
    matches = []
    for template in bank.templates:
        if template.senders is not None and sender not in template.senders:
            continue
        subject = template.subject
        if subject is not None:
            if len(subjects) != 1:
                continue
            if not (subject(subjects[0]) if callable(subject) else subjects[0] == subject):
                continue
        alternatives = [template.parse(text) for text in texts]
        if template.headers_match is not None:
            for rows in alternatives:
                for i, row in enumerate(rows):
                    if row["status"] == "parsed" and (
                        len(subjects) != 1
                        or not template.headers_match(sender, subjects[0], row)
                    ):
                        rows[i] = {"status": "needs_review", "reason": "conflicting_headers"}
        if any(alternatives):
            matches.append((template, alternatives))
    if len(matches) == 1:
        template, alternatives = matches[0]
        return events(raw, alternatives, bank, template)
    if not matches:
        return events(raw, [[]], bank, None)
    review = {"status": "needs_review", "reason": "ambiguous_template"}
    return events(raw, [[review]], bank, None)


def main() -> int:
    parser = argparse.ArgumentParser(prog="bancartero")
    parser.add_argument("command", choices=["parse", "banks", "schema"])
    command = parser.parse_args().command
    if command == "schema":
        print(json.dumps(schema(), indent=2))
        return 0
    if command == "banks":
        for bank in discover():
            print(bank.name, ", ".join(template.id for template in bank.templates), sep=": ")
        return 0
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
