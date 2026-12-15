"""Build the offline contract from the same registrations used for parsing."""

from .banks import discover

_SHAPES = {
    "offset_card": {
        "properties": {
            "occurred_at": {
                "type": "string",
                "pattern": "^[0-9]{4}-(0[1-9]|1[0-2])-(0[1-9]|[12][0-9]|3[01])T([01][0-9]|2[0-3]):[0-5][0-9](:[0-5][0-9])?-06:00$",
            }
        },
        "required": ["occurred_at"],
    },
    "local_receipt": {
        "properties": {
            "currency": {"const": "CRC"},
            "local_time": {
                "type": "string",
                "pattern": "^[0-9]{4}-(0[1-9]|1[0-2])-(0[1-9]|[12][0-9]|3[01])T([01][0-9]|2[0-3]):[0-5][0-9]$",
            },
            "reference": {"type": "string", "pattern": "^[0-9]{10}$"},
        },
        "required": ["local_time", "reference"],
    },
}
_PARSED = {"properties": {"status": {"const": "parsed"}}}


def schema() -> dict[str, object]:
    variants = []
    for bank in discover():
        for template in bank.templates:
            statuses = ["parsed", "needs_review"]
            if template.can_ignore:
                statuses.append("ignored")
            variants.append(
                {
                    "properties": {
                        "bank": {"const": bank.name},
                        "template": {"const": template.id},
                        "status": {"enum": statuses},
                    },
                    "if": _PARSED,
                    "then": {
                        "$ref": f"#/$defs/{template.shape}",
                        "properties": {
                            "kind": {"const": template.kind},
                            "direction": {"const": template.direction},
                        },
                        "required": ["kind", "direction"],
                    },
                }
            )
        if len(bank.templates) > 1:
            variants.append(
                {
                    "properties": {
                        "bank": {"const": bank.name},
                        "template": {"const": bank.review_id},
                        "status": {"const": "needs_review"},
                    }
                }
            )
    return {
        "$schema": "https://json-schema.org/draft/2020-12/schema",
        "title": "Bancartero offline event v1",
        "type": "object",
        "properties": {
            "schema_version": {"const": 1},
            "event_id": {"type": "string", "pattern": "^[a-f0-9]{64}$"},
            "trust": {"const": "unverified"},
        },
        "required": ["schema_version", "event_id", "trust", "template", "bank", "status"],
        "unevaluatedProperties": False,
        "$defs": _SHAPES,
        "oneOf": variants,
        "if": _PARSED,
        "then": {
            "properties": {
                "currency": {"enum": ["CRC", "USD"]},
                "amount": {
                    "type": "string",
                    "pattern": "^(?!0\\.00$)(0|[1-9][0-9]*)\\.[0-9]{2}$",
                },
                "instrument_last4": {"type": "string", "pattern": "^[0-9]{4}$"},
                "merchant": {"type": "string", "minLength": 1},
                "reference": {"type": "string", "minLength": 1},
            },
            "required": ["currency", "amount", "instrument_last4", "merchant"],
        },
        "else": {
            "properties": {"reason": {"type": "string", "pattern": "^[a-z][a-z0-9_]*$"}},
            "required": ["reason"],
        },
    }
