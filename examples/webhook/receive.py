import hmac
import json
from email.message import Message
from typing import Any

from jsonschema import Draft202012Validator

from bancartero.schema import schema


def receive(body: bytes, headers: Message, key: bytes) -> dict[str, Any]:
    """Verify a POST before parsing it. Keep the final newline in body."""
    signatures = headers.get_all("X-Hub-Signature-256", [])
    expected = "sha256=" + hmac.digest(key, body, "sha256").hex()
    if (
        len(key) < 32
        or len(signatures) != 1
        or not hmac.compare_digest(signatures[0].encode(), expected.encode())
    ):
        raise ValueError("Invalid signature")
    if headers.get_all("Content-Type") != ["application/json"]:
        raise ValueError("Expected JSON")

    event = json.loads(body.decode("utf-8"))
    if (
        not isinstance(event, dict)
        or not Draft202012Validator(schema(watch=True)).is_valid(event)
        or headers.get_all("Idempotency-Key") != [event["event_id"]]
    ):
        raise ValueError("Invalid watcher event")
    return event
