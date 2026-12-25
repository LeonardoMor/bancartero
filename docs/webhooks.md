# Signed webhook delivery

**English** · [Español](webhooks.es.md)

Use one trusted receiver **instead of** [file delivery](delivery.md) for a [watcher](watch.md) database. Both use the same delivery ledger. First use can send the entire pending history, including financial details. Changing the URL does not replay completed events.

Mount a standalone `/webhook.toml` and its signing key read-only, outside the state directory. Protect the configuration from edits: it controls where the events go. Neither file may alias the database or its SQLite sidecars.

```toml
url = "https://receiver.example.invalid/events"
secret_file = "/run/secrets/webhook"
timeout = 10
# statuses = ["parsed", "needs_review"]
```

- `url` and `secret_file` are required. Use HTTPS with a valid certificate. Plain HTTP is only for a literal loopback IP such as `127.0.0.1` or `[::1]`, not `localhost`. No URL credentials, fragments, redirects or environment proxies.
- Use an absolute path to a regular, non-symlink file owned by the runtime user, mode `0400` or `0600`. Share a dedicated random key with the receiver, never a mailbox password. Use 32–4095 printable ASCII characters without spaces, optionally followed by one LF. That LF is **not** part of the key.
- `timeout` is a positive integer socket timeout in seconds (default `10`). `statuses` defaults to all three: `parsed`, `needs_review`, `ignored`. If supplied, use a nonempty array of these names. Unknown keys are rejected.

Start one container with `docker compose up -d run-webhook`. It runs `run --config /config.toml --webhook /webhook.toml`. For [separate containers](docker.md#optional-two-container-setup), initialize the checkpoint before starting the publisher. The publisher-only command needs the existing writable state volume and network access to the receiver.

Run this command from the configured private Compose directory instead of the combined `run-webhook` service, never alongside another publisher:

```sh
docker compose run --rm -T webhook deliver --database /state/events.sqlite --webhook /webhook.toml --follow
```

**Filtering is final.** Excluded events count as `filtered` without a request. Like acknowledged events, they leave the pending queue and their payloads are deleted by default. Widening the filter later does not recover them.

## Receiver contract

1. Accept one `POST` with `Content-Type: application/json` per event. Verify `X-Hub-Signature-256` with a constant-time comparison against `sha256=` followed by the lowercase hexadecimal HMAC-SHA256 of the **exact raw request body**, including the final LF. Do not parse, trim or reserialize before verification.
2. Decode the UTF-8 JSON object, validate against `schema --watch` and require `Idempotency-Key` to equal the signed body's `event_id`. Treat fields as untrusted. Do not log the key, events or response bodies.
3. Commit the event and its unique ID together to durable storage **before** returning any `2xx`. Return a complete HTTP response, preferably `204 No Content`. Use CRLF-terminated headers and at most 64 KiB of response body; the body is discarded after checking framing. Delivery is at least once: a timeout or crash can replay an accepted event. Acknowledge an identical duplicate without repeating the side effect; stop and investigate conflicting data for an existing ID.

A transport failure or any non-`2xx` response, including a redirect, leaves the event pending. `--follow` retries with backoff; a persistent rejection blocks later events. Monitor failures and queue depth. An acknowledgement means durable receipt, not settlement. Different notices about one transaction can have different IDs.
