# Bancartero

Turn Costa Rican bank notification emails into structured transaction events, without giving an automation tool your mailbox or bank login.

**Private preview.** Bancartero (*banco* + *cartero*) reads one email from standard input. It recognizes [selected notices](docs/formats.md) from BAC Credomatic, Banco Nacional, Banco de Costa Rica, Banco Popular, Davivienda, MultiMoney, Promerica and Wink. The offline parser does not connect to a mailbox or authenticate senders. The opt-in [Gmail watcher](docs/watch.md) checkpoints new mail locally. The separate [file publisher](docs/delivery.md) hands those events to any local consumer. No mode makes bookings or requires an AI model. No image is published. The [implementation plan](docs/implementation-plan.md) covers monitoring, delivery and release.

See [Docker Compose and rollback](docs/docker.md) for an offline start, opt-in services and release checks.

## Try a synthetic notice

From the repository root, build locally and run without a network or writable filesystem:

```sh
docker buildx build --load -t bancartero:test .
docker run --rm -i --network none --read-only bancartero:test parse < tests/fixtures/bac/purchase.mime
```

Expect a `parsed` event for `Example Market`, `12450.00` CRC. Each output line is a [v1 JSON event](schema/event-v1.json). Identical input bytes and row position produce the same ID. Distinct emails about the same purchase can have different IDs. Never treat those IDs as proof of distinct bank transactions.

- `parsed`: extracted transaction details, **not** verified settlement. Use `amount` for calculations (positive ASCII decimal string, period and exactly two fractional digits, no grouping) and `amount_raw` for the [original numeric spelling](docs/formats.md#monetary-fields). All offline events have `trust: unverified`; do not use them for automatic writes.
- `needs_review`: unknown layout, conflicting evidence or incomplete transaction details. See [recognized formats](docs/formats.md). Transfer direction is relative to the named account, not the mailbox owner.
- `ignored`: recognized non-purchase outcome such as a decline.

Exit `0` means the message was processed, including review outcomes. An unknown address on a registered bank domain produces an unverified `unknown_sender` review, never a transaction. Unrelated domains produce no events. Exit `1` means the message was invalid or unsupported; `2` indicates bad arguments. Size limit: 1 MiB. Keep stdout private: it may contain financial details.

## Bank modules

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
