"""One offline identity per source message and row, not per amount or template."""

from hashlib import sha256


def events(
    raw: bytes, alternatives: list[list[dict[str, str]]], *, bank: str = "BAC"
) -> list[dict[str, str | int]]:
    rows, *others = alternatives
    conflict = {"status": "needs_review", "reason": "conflicting_bodies"}
    if any(len(other) != len(rows) for other in others):
        rows = [conflict]
    elif not rows:
        rows = [{"status": "needs_review", "reason": "unknown_template"}]
    elif others:
        rows = [
            row if all(other[i] == row for other in others) else conflict
            for i, row in enumerate(rows)
        ]

    digest = sha256(raw + b"\0")
    results: list[dict[str, str | int]] = []
    for index, row in enumerate(rows):
        identity = digest.copy()
        identity.update(str(index).encode())
        event: dict[str, str | int] = {
            **{key: value for key, value in row.items() if not key.startswith("_")},
            "schema_version": 1,
            "trust": "unverified",
            "template": f"{bank.lower()}.card.v1",
            "bank": bank,
            "event_id": identity.hexdigest(),
        }
        if bank == "BAC" and row["status"] == "parsed":
            event.update(kind="card_purchase", direction="debit")
        results.append(event)
    return results
