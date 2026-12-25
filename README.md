# Bancartero

**English** · [Español](README.es.md)

Turn Costa Rican bank notification emails into structured transaction events, without giving an automation tool your mailbox or bank login.

Bancartero runs in Docker. It delivers JSON files or signed webhooks. It never books transactions or requires an AI model.

## What arrives in Gmail

![BAC purchase notification: CRC 12,450.00 at Example Market](docs/gmail.png)

*Gmail view recreated from a [fictional email](tests/fixtures/bac/purchase.mime).*

## What Bancartero returns

```json
{
  "amount": "12450.00",
  "amount_raw": "12,450.00",
  "bank": "BAC",
  "currency": "CRC",
  "direction": "debit",
  "event_id": "a4606fb0aff139f7fe880a4ac7a989b52682dd36aad38928602b2c5d31d970fa",
  "instrument_last4": "0000",
  "kind": "card_purchase",
  "merchant": "Example Market",
  "occurred_at": "2026-10-14T17:22:00-06:00",
  "reference": "00012345",
  "schema_version": 1,
  "status": "parsed",
  "template": "bac.card.v1",
  "trust": "unverified"
}
```

[Run this example](#try-a-synthetic-notice) with Docker. This is the complete `parse` output, formatted for readability. Offline parsing can't authenticate the sender, so `trust` is `unverified`.

## Examples

- [Bank parser](examples/demo/) — add a bank with two notification formats.
- [Hermes](examples/hermes/) — categorize a purchase and send a notification.
- [Webhook](examples/webhook/) — verify a signed POST before reading its JSON.
- [YNAB](examples/ynab/) — preview a transaction without submitting it.

The [sample event](examples/purchase.json) comes from a simulated watcher, so it has a verified sender and a mailbox-based ID. Run the examples with [uv](#development) from the repository root.

## Run with Docker

**Run one container to watch Gmail and deliver events.** After [setup](docs/docker.md#optional-services), choose one destination:

- JSON files: `docker compose up -d run`
- [Signed webhooks](docs/webhooks.md): `docker compose up -d run-webhook`

One process runs two threads. The [watcher](docs/watch.md) saves events and the mailbox checkpoint together in SQLite. The [publisher](docs/delivery.md) retries independently and removes acknowledged payloads by default. On first use, the service starts at the current end of the mailbox. It initializes the database itself; no separate scan is needed.

**Upgrading from 0.1.x:** Stop both old containers before starting the combined service. Keep the same state directory and destination. The combined service has access to Gmail and the destination. For [credential isolation](docs/docker.md#optional-two-container-setup), the separate services remain available and require an initialized database. `watch` alone does not deliver.

**Offline use needs only one short-lived container.** The `parse` command reads one email from standard input without connecting to Gmail or authenticating the sender. To list supported banks without starting either worker:

```sh
docker pull ghcr.io/leonardomor/bancartero:0.2.1
docker compose run --rm -T offline banks
```

Use the [Compose file](compose.yaml) and [setup guide](docs/docker.md). No ports are exposed; mail and delivery are opt-in. See the [CLI guide and host setup](docs/cli.md), [configuration reference](docs/configuration.md), the [Hermes consumer](examples/hermes/README.md) and its reusable [skill](skills/bancartero/SKILL.md).

## Try a synthetic notice

From the repository root, build locally and run without a network or writable filesystem:

```sh
docker buildx build --load -t bancartero:test .
docker run --rm -i --network none --read-only bancartero:test parse < tests/fixtures/bac/purchase.mime
```

Expect a `parsed` event for `Example Market`, `12450.00` CRC. Each output line is a [v1 JSON event](schema/event-v1.json). Identical input bytes and row position produce the same ID. Distinct emails about the same purchase can have different IDs. Never treat those IDs as proof of distinct bank transactions.

[Transfer details](docs/formats.md#transfer-details) can include names, account suffixes and free-text concepts. Treat them as sensitive, untrusted data. If upgrading from before 0.1.1, update strict receivers using `schema --watch` before sending events.

- `parsed`: extracted transaction details, **not** verified settlement. Use `amount` for calculations (positive ASCII decimal string, period and exactly two fractional digits, no grouping) and `amount_raw` for the [original numeric spelling](docs/formats.md#monetary-fields). All offline events have `trust: unverified`; do not use them for automatic writes.
- `needs_review`: unknown layout, conflicting evidence or incomplete transaction details. For watcher events, [match the original Gmail message](docs/watch.md#matching-a-gmail-message-to-a-watcher-event) by full event ID, not by subject or time. Transfer direction is relative to the named account, not the mailbox owner.
- `ignored`: recognized non-purchase outcome such as a decline.

Exit `0` means the message was processed, including review outcomes. An unknown address on a registered bank domain produces an unverified `unknown_sender` review, never a transaction. Unrelated domains produce no events. Exit `1` means the message was invalid or unsupported; `2` indicates bad arguments. Size limit: 1 MiB. Keep stdout private: it may contain financial details.

## Bank modules

Bancartero (*banco* + *cartero*) recognizes [selected notices](docs/formats.md) from BAC Credomatic, Banco Nacional, Banco de Costa Rica, Banco Popular, Davivienda, MultiMoney, Promerica and Wink.

Run `docker run --rm --network none --read-only bancartero:test banks` to list the templates bundled in your image. See [Contributing a parser](CONTRIBUTING.md) for a working two-template example. Adding a bank means adding a package and rebuilding the image, not installing code from email or a plugin server.

## Development

Use Python 3.14, uv and the OpenSSL CLI (for the disposable loopback TLS test). The runtime uses only the standard library.

```sh
uv sync --locked --dev
uv run --locked pytest -q
uv run --locked ruff check .
uv run --locked ruff format --check .
uv run --locked mypy src tests examples
```

See [watcher replay checks](docs/replay.md), [format coverage](docs/formats.md) and the [MIT attribution for Movo](THIRD_PARTY_NOTICES).

**Privacy:** Never submit real bank emails, screenshots, headers, account data or credentials in issues, commits or test fixtures. Reconstruct the relevant layout using fictitious data.

[MIT license](LICENSE)
