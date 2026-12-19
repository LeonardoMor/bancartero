"""One offline identity per source message and row, not per amount or template."""

from hashlib import sha256

from .banks import Bank, Template

MAX_DETAIL = 200  # Longest bounded concept in the supported layouts (BAC local).

type Event = dict[str, str | int | dict[str, str]]


def _detail(value: str) -> str:
    # Apply the same privacy limit as merchant text, without dropping the transfer.
    return value if len(value) <= MAX_DETAIL and sum(c.isdigit() for c in value) < 13 else ""


def _transfer(event: Event, row: dict[str, str]) -> None:
    # Resolve the two roles only after MIME agreement and final direction selection.
    reported = "destination" if event["direction"] == "credit" else "source"
    for role in ("source", "destination"):
        suffix = row.get("account_last4" if role == reported else "counterparty_account_last4")
        party = {"account_last4": suffix} if suffix else {}
        for key in ("holder", "name"):
            if text := _detail(row.get(f"_{role}_{key}", "")):
                party[key] = text
        if party:
            event[role] = party
    if concept := _detail(row.get("_concept", "")):
        event["concept"] = concept


def events(
    raw: bytes, alternatives: list[list[dict[str, str]]], bank: Bank, template: Template | None
) -> list[Event]:
    rows, *others = alternatives
    conflict = {"status": "needs_review", "reason": "conflicting_bodies"}
    if any(len(other) != len(rows) for other in others):
        rows = [conflict]
    elif not rows:
        rows = [{"status": "needs_review", "reason": "unknown_template"}]
    elif others:
        # Compare canonical values and private evidence; retain the first part's spelling.
        def evidence(row: dict[str, str]) -> dict[str, str]:
            return {k: v for k, v in row.items() if k != "amount_raw"}

        rows = [
            row if all(evidence(other[i]) == evidence(row) for other in others) else conflict
            for i, row in enumerate(rows)
        ]

    digest = sha256(raw + b"\0")
    results: list[Event] = []
    for index, row in enumerate(rows):
        identity = digest.copy()
        identity.update(str(index).encode())
        event: Event = {
            **{key: value for key, value in row.items() if not key.startswith("_")},
            "schema_version": 1,
            "trust": "unverified",
            "template": template.id if template else bank.review_id,
            "bank": bank.name,
            "event_id": identity.hexdigest(),
        }
        if row["status"] == "parsed":
            assert template is not None
            event["kind"] = template.kind
            if template.direction != "from_row":
                event["direction"] = template.direction
            if template.kind == "transfer":
                _transfer(event, row)
        results.append(event)
    return results
