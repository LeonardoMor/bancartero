"""Read one card purchase from a trusted watcher feed, not offline parse output."""

import json
import sys
from typing import Any

from jsonschema import Draft202012Validator

from bancartero.schema import schema


def read_purchase() -> dict[str, Any]:
    try:
        event = json.load(sys.stdin)
    except ValueError:
        sys.exit("Invalid JSON")
    validator = Draft202012Validator(schema(watch=True))
    if not isinstance(event, dict) or not validator.is_valid(event):
        sys.exit("Invalid watcher event")
    if event["status"] != "parsed" or event["template"] != "bac.card.v1":
        sys.exit("Expected a parsed BAC card purchase")
    return event
