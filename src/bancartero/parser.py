"""Offline MIME routing, shared by the CLI and the authenticated watcher."""

from email import policy
from email.parser import BytesHeaderParser
from email.utils import getaddresses

from .banks import routes
from .events import events
from .mail import bodies


def parse(raw: bytes) -> list[dict[str, str | int]]:
    texts = bodies(raw)
    headers = BytesHeaderParser().parsebytes(raw)
    senders = getaddresses(headers.get_all("From", []))
    if len(senders) != 1:
        return []
    sender = senders[0][1].lower()
    addresses, domains = routes()
    bank = addresses.get(sender)
    if bank is None:
        local, _, domain = sender.partition("@")
        if not local or domain not in domains:
            return []
        review = {"status": "needs_review", "reason": "unknown_sender"}
        return events(raw, [[review]], domains[domain], None)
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
                if template.latin1_subject is None:
                    continue
                # Decoded replacement characters cannot distinguish different legacy bytes.
                original = next(
                    (v for k, v in headers.raw_items() if k.lower() == "subject"), ""
                )
                if original.encode("ascii", "surrogateescape") != template.latin1_subject:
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
