"""Build the event contract from the same registrations used for parsing."""

from .banks import discover
from .events import MAX_DETAIL
from .money import NUMBER

_LAST4 = {"type": "string", "pattern": "^[0-9]{4}$"}
_MINUTES = "[0-9]{4}-(0[1-9]|1[0-2])-(0[1-9]|[12][0-9]|3[01])T([01][0-9]|2[0-3]):[0-5][0-9]"
_TIME = _MINUTES + "(:[0-5][0-9])?"
_OFFSET = {"type": "string", "pattern": "^" + _TIME + "-06:00$"}
_SECONDS = _MINUTES + ":[0-5][0-9]"


def _referenced(time_pattern: str, width: int) -> dict[str, object]:
    return {
        "properties": {
            "local_time": {"type": "string", "pattern": "^" + time_pattern + "$"},
            "reference": {"type": "string", "pattern": f"^[0-9]{{{width}}}$"},
        },
        "required": ["local_time", "reference"],
    }


_TEXT = {"type": "string", "minLength": 1, "maxLength": MAX_DETAIL}


def _party(**fields: object) -> dict[str, object]:
    return {
        "type": "object",
        "properties": fields,
        "minProperties": 1,
        "additionalProperties": False,
    }


_SHAPES = {
    "account_seconds_ref25": {
        "$ref": "#/$defs/transfer",
        "allOf": [_referenced(_SECONDS, 25)],
        "properties": {
            "counterparty_account_last4": _LAST4,
            "source": _party(account_last4=_LAST4, holder=_TEXT),
            "destination": _party(account_last4=_LAST4, holder=_TEXT),
            "concept": _TEXT,
        },
    },
    "merchant_seconds": {
        "properties": {
            "merchant": {"type": "string", "minLength": 1},
            "local_time": {"type": "string", "pattern": "^" + _SECONDS + "$"},
            "currency": {"const": "CRC"},
            "reference": False,
        },
        "required": ["merchant", "local_time"],
    },
    "card_seconds_ref12": {"$ref": "#/$defs/card", **_referenced(_SECONDS, 12)},
    "card_minutes_ref12": {"$ref": "#/$defs/card", **_referenced(_MINUTES, 12)},
    "mobile_transfer": {
        "allOf": [_referenced(_SECONDS, 25)],
        "properties": {
            "currency": {"const": "CRC"},
            "source": _party(name=_TEXT),
            "destination": _party(name=_TEXT),
            "concept": _TEXT,
        },
    },
    "mobile_minutes": _referenced(_MINUTES, 25),
    "account_minutes": {
        "properties": {
            "account_last4": _LAST4,
            "local_time": {"type": "string", "pattern": "^" + _MINUTES + "$"},
            "reference": {
                "type": "string",
                "pattern": r"^([0-9]{25}|FT[0-9]{5}[A-Z]{5})(?![\s\S])",
            },
        },
        "required": ["account_last4", "local_time", "reference"],
        "if": {"properties": {"reference": {"pattern": "^FT"}}},
        "then": {"properties": {"currency": {"const": "CRC"}, "direction": {"const": "debit"}}},
    },
    "notice": False,
    "card": {
        "properties": {
            "instrument_last4": _LAST4,
            "merchant": {"type": "string", "minLength": 1},
        },
        "required": ["instrument_last4", "merchant"],
    },
    "transfer": {
        "properties": {
            "account_last4": _LAST4,
            "reference": {"type": "string", "pattern": "^[0-9]+$"},
        },
        "required": ["account_last4", "reference"],
    },
    "offset_transfer": {
        "$ref": "#/$defs/transfer",
        "properties": {
            "occurred_at": _OFFSET,
            "counterparty_account_last4": _LAST4,
            "source": _party(account_last4=_LAST4),
            "destination": _party(account_last4=_LAST4),
            "concept": _TEXT,
        },
        "required": ["occurred_at"],
    },
    "named_credit": {
        "$ref": "#/$defs/local_transfer",
        "properties": {
            "source": _party(name=_TEXT),
            "destination": _party(account_last4=_LAST4),
            "concept": _TEXT,
        },
    },
    "named_accounts": {
        "$ref": "#/$defs/local_transfer",
        "properties": {
            "counterparty_account_last4": _LAST4,
            "source": _party(account_last4=_LAST4, name=_TEXT),
            "destination": _party(account_last4=_LAST4, name=_TEXT),
            "concept": _TEXT,
        },
    },
    "local_transfer": {
        "$ref": "#/$defs/transfer",
        "properties": {
            "local_time": {"type": "string", "pattern": "^" + _MINUTES + ":[0-5][0-9]$"},
        },
        "required": ["local_time"],
    },
    "local_service": {
        "$ref": "#/$defs/transfer",
        "properties": {
            "currency": {"const": "CRC"},
            "reference": {"type": "string", "pattern": "^[0-9]{9}$"},
            "local_time": {
                "type": "string",
                "pattern": "^" + _MINUTES + ":[0-5][0-9][.][0-9]{3}$",
            },
        },
        "required": ["local_time"],
    },
    "local_payment": {
        "$ref": "#/$defs/local_transfer",
        "properties": {"instrument_last4": _LAST4},
        "required": ["instrument_last4"],
    },
    "local_cash": {
        "properties": {
            "local_time": {"type": "string", "pattern": "^" + _MINUTES + ":[0-5][0-9]$"}
        },
        "required": ["local_time"],
        "not": {"required": ["reference"]},
    },
    "offset_card": {
        "$ref": "#/$defs/card",
        "properties": {"occurred_at": _OFFSET},
        "required": ["occurred_at"],
    },
    "local_card_seconds": {
        "$ref": "#/$defs/card",
        "properties": {
            "local_time": {"type": "string", "pattern": "^" + _MINUTES + ":[0-5][0-9]$"},
            "reference": {"type": "string", "pattern": "^[0-9]{7}$"},
        },
        "required": ["local_time", "reference"],
    },
    "local_card": {
        "$ref": "#/$defs/card",
        "properties": {
            "local_time": {"type": "string", "pattern": "^" + _MINUTES + "$"},
            "reference": {"type": "string", "pattern": "^[0-9]{8}([0-9]{4})?$"},
        },
        "required": ["local_time", "reference"],
    },
    "local_receipt": {
        "$ref": "#/$defs/card",
        "properties": {
            "currency": {"const": "CRC"},
            "local_time": {"type": "string", "pattern": "^" + _MINUTES + "$"},
            "reference": {"type": "string", "pattern": "^[0-9]{10}$"},
        },
        "required": ["local_time", "reference"],
    },
}
_PARSED = {"properties": {"status": {"const": "parsed"}}}


def schema(*, watch: bool = False) -> dict[str, object]:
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
                            "direction": {"enum": ["credit", "debit"]}
                            if template.direction == "from_row"
                            else {"const": template.direction},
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
    if watch:
        variants.append(
            {
                "properties": {
                    "bank": {"const": "Unknown"},
                    "template": {"const": "mail.review.v1"},
                    "status": {"const": "needs_review"},
                    "trust": {"const": "unverified"},
                    "reason": {"const": "header_too_large"},
                }
            }
        )
    return {
        "$schema": "https://json-schema.org/draft/2020-12/schema",
        "title": "Bancartero watcher event v1" if watch else "Bancartero offline event v1",
        "type": "object",
        "properties": {
            "schema_version": {"const": 1},
            "event_id": {"type": "string", "pattern": "^[a-f0-9]{64}$"},
            "trust": {"enum": ["verified", "unverified"]} if watch else {"const": "unverified"},
        },
        "required": ["schema_version", "event_id", "trust", "template", "bank", "status"],
        "unevaluatedProperties": False,
        "$defs": _SHAPES,
        "oneOf": variants,
        **(
            {
                "allOf": [
                    {
                        "if": {"properties": {"trust": {"const": "unverified"}}},
                        "then": {"properties": {"status": {"const": "needs_review"}}},
                    }
                ]
            }
            if watch
            else {}
        ),
        "if": _PARSED,
        "then": {
            "properties": {
                "currency": {"enum": ["CRC", "USD"]},
                "amount_raw": {
                    "type": "string",
                    "description": "Original numeric token, preserving grouping and decimals without currency.",
                    "pattern": rf"^(?!0(?:[.,]0{{1,2}})?$){NUMBER}(?![\s\S])",
                },
                "amount": {
                    "description": "Positive ASCII decimal string, no grouping or sign, period and exactly two fractional digits. Direction is separate.",
                    "type": "string",
                    "pattern": r"^(?!0\.00$)(0|[1-9][0-9]*)\.[0-9]{2}(?![\s\S])",
                },
                "reference": {"type": "string", "minLength": 1},
            },
            "required": ["currency", "amount", "amount_raw"],
            "if": {
                "properties": {"kind": {"const": "transfer"}},
                "required": ["account_last4"],
            },
            "then": {
                "if": {"properties": {"direction": {"const": "credit"}}},
                "then": {"required": ["destination"]},
                "else": {"required": ["source"]},
                "dependentRequired": {"counterparty_account_last4": ["source", "destination"]},
            },
        },
        "else": {
            "properties": {"reason": {"type": "string", "pattern": "^[a-z][a-z0-9_]*$"}},
            "required": ["reason"],
        },
    }
