# Verify a signed webhook

**English** · [Español](README.es.md)

[receive.py](receive.py) checks the signature over the **original bytes**, including
the final newline. Only then does it validate the JSON and match `Idempotency-Key`
to `event_id`.

From the repository root, send the [sample](../purchase.json) to a loopback test
server and verify the captured POST. The test also rejects a trimmed body and a
changed ID:

```sh
uv run --locked pytest -q tests/test_webhook.py::test_example_receiver
```

This tests verification, not durable delivery. A [production receiver](../../docs/webhooks.md#receiver-contract)
must store and deduplicate the event before returning `2xx`.
