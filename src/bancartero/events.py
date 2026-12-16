"""One offline identity per source message and row, not per amount or template."""

from hashlib import sha256

from .banks import Bank, Template


def events(
    raw: bytes, alternatives: list[list[dict[str, str]]], bank: Bank, template: Template | None
) -> list[dict[str, str | int]]:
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
    results: list[dict[str, str | int]] = []
    for index, row in enumerate(rows):
        identity = digest.copy()
        identity.update(str(index).encode())
        event: dict[str, str | int] = {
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
        results.append(event)
    return results
