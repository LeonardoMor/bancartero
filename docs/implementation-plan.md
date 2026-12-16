# Bancartero implementation plan

**Status:** offline parser and [Gmail watcher preview](watch.md); live validation, delivery and release are pending. **Release policy:** keep source and images private until the owner reviews the first release. **License:** MIT. **Distribution:** one Docker image on GHCR, including the CLI. No host installer, AUR recipe, npm or PyPI distribution.

## Purpose and limits

Convert Costa Rican banking emails into portable, validated events. The same Python code must handle an offline message and a live IMAP notification. The service needs no online banking credentials, budget access, language model or inbound public port. A bank debit is not necessarily an expense; an authorization is not a settled charge. The consumer owns those decisions.

**Data flow:** read-only mailbox or standard input → bounded MIME decoding → bank-specific template → strict validation → event(s) → durable delivery. Offline parsing ends at standard output; it must never contact a network, open a mailbox or trigger a delivery.

## Decisions

- Use Python 3.14, `uv` with a committed lockfile, `pytest`, Ruff and mypy. Prefer `email`, `decimal`, `zoneinfo`, `imaplib`, `sqlite3`, `tomllib`, `json` and `hmac`. Add a runtime dependency only for a demonstrated gap, such as HTML table decoding. Keep development tools out of the runtime image.
- A versioned JSON Schema is the compatibility contract. Emit newline-delimited JSON, one record per event. Preserve source precision and direction. Separate transaction amount from billed amount. Use positive decimal strings and explicit currencies, not floats, implicit signs or FX guesses. Use `America/Costa_Rica` only where the source format establishes local time. Do not substitute delivery time, today's date, CRC or an assumed debit.
- Distinguish `parsed`, `needs_review` and `ignored`. Require a stable event ID, schema version, template identity, trust state and outcome. Review events explain missing evidence with machine-readable codes. Only parsed events with verified mail provenance are candidates for automation. Offline data is unverified by default. A verified decline is ignored, not recorded as spending. An unknown transactional template goes to review, not silent discard.
- Store only necessary normalized data; never full card numbers, raw MIME or credentials. Treat all email fields as data, never as instructions. No email replies, link fetching, remote images, attachment execution or payload logging.

Illustrative offline record (synthetic, not a support claim):

```json
{
  "schema_version": 1,
  "event_id": "synthetic-001",
  "template": "bac.card.v1",
  "trust": "unverified",
  "status": "parsed",
  "bank": "BAC",
  "kind": "card_purchase",
  "direction": "debit",
  "amount": "12450.00",
  "currency": "CRC",
  "occurred_at": "2026-10-14T17:22:00-06:00",
  "instrument_last4": "0000",
  "merchant": "Example Market",
  "reference": "EXAMPLE-123"
}
```

## Delivery milestones

Work in order. For every behavior, commit the smallest reproducible failing test before or alongside its fix, verify it fails for the expected reason, implement it and run the full suite. Keep mechanical ports, intentional behavior changes and new templates separately reviewable. Document unsupported layouts instead of claiming whole-bank coverage.

### M1 — Offline BAC vertical slice

- [x] Add `pyproject.toml`, `uv.lock`, `src/bancartero/__main__.py`, `events.py` and `schema/event-v1.json`. Define CLI exit codes and separate diagnostics on stderr from JSON on stdout. Test schema validation and exact serialized values in `tests/test_events.py`.
- [x] Build synthetic plain-text and HTML cases under `tests/fixtures/bac/`. Generate MIME from fictional content in tests, not exported mail. Cover folded headers, quoted-printable, charsets, duplicate text/HTML alternatives, malformed and oversized input. Implement bounded decoding in `src/bancartero/mail.py`.
- [x] Port the BAC purchase template into `src/bancartero/banks/bac/card.py` from [Movo's pinned parser tree](https://github.com/jbrown230/Movo/tree/4352efcd7063722c6ae268f5d2318bd62d28ec61/web/src/domain/emailParser). Include the complete [upstream MIT notice](https://github.com/jbrown230/Movo/blob/4352efcd7063722c6ae268f5d2318bd62d28ec61/LICENSE) in `THIRD_PARTY_NOTICES` with the first derivative code and copy it into the image. Track source files and intentional differences. Do not import the application or its user data.
- [x] Compare known safe fixture outputs with upstream. Test both currencies, local midnight, separator variants, a declined purchase, missing date, conflicting amounts and missing currency in `tests/banks/test_bac.py`. Validate every item; never stop at the first approved row.
- [x] Run read-only CI on pull requests and pushes to `master` after M1. Keep image publication separate.

**Exit:** repeated offline runs return identical IDs and exact expected values, with no network or persistence. Missing evidence never produces a guessed transaction. Provide a local image build and `docker run --rm -i --network none bancartero:test parse < tests/fixtures/bac/purchase.mime` smoke test using an authored synthetic fixture.

### M2 — Promerica and format coverage

- [x] Obtain permission before inspecting any private samples. Identify a real Promerica layout outside Git, reconstruct it with fictitious fields and test variants in `tests/banks/test_promerica.py`. If that evidence is unavailable, mark the format blocked and continue independent work. Do not infer support from another issuer.
- [x] Implement `src/bancartero/banks/promerica/card.py` independently of delivery, with positive and negative fixtures. Keep extraction logic and cases portable for a possible separate upstream contribution. No upstream PR without review.
- [x] Add BAC SINPE and local destination receipts; see [coverage and limitations](formats.md).
- [x] BAC payments and cardless withdrawal notices; Banco Nacional purchase voucher fixture preview.
- [x] Davivienda savings account and card fixture preview; two-account transfer receipts require review.
- [x] Evaluate BCR, Banco Popular and Wink by format; see the [coverage limits](formats.md).
- [ ] Continue testing credit vs debit, self-transfers with incomplete counterpart data, reversals, multiple items per message and legitimate equal-value transactions. Never treat demo-only layouts as real support.
- [ ] Maintain `docs/formats.md`: bank, notice type, direction, currencies, test provenance, validation status and known gaps.

**Exit:** each supported format has positive, negative and ambiguity cases plus an independently verified sample shape. Track parse coverage and false positives separately. Unverified templates cannot enable unattended use.

### M3 — Read-only IMAP watcher

- [x] Add `config.example.toml`, `src/bancartero/config.py` and `watch.py`. Validate TLS, mailbox selection, provider trust rules and secret file permissions. No secret values in CLI arguments. For Gmail, prefer All Mail over unread-only or label-only discovery. Use read-only selection and non-marking fetches. Preserve flags.
- [x] Filter candidate envelopes before fetching bodies. Require trusted receiving-server authentication results aligned with an allowed bank sender. Never trust a display name or arbitrary authentication header. Hold unverifiable mail without forwarding untrusted payloads.
- [x] Implement startup catch-up, periodic scans, bounded IDLE renewal, disconnect recovery and backoff. Default to new mail on first start; historical scans require explicit scope and dry-run. Track mailbox, UIDVALIDITY and UID. On reset, perform bounded overlap recovery or stop for review if continuity cannot be established.
- [x] Persist normalized items and checkpoint atomically in SQLite via `src/bancartero/store.py`. Derive stable IDs from mailbox-independent message evidence and item identity, not amount/date alone. Prefer provider-stable IDs when available. Keep template versions outside the deduplication key. Do not merge separate notices for one financial event here.
- [ ] Separately authorized read-only Gmail compatibility test. No live access required by CI.

**Exit:** `tests/test_watch.py` and `tests/test_store.py` simulate delivery while disconnected, already-read mail, crash before commit, UID reset, spoofing, duplicate mail and multiple rows. Every eligible item is recoverable; no mailbox mutation. Require a separately approved live read-only smoke test before claiming provider compatibility.

### M4 — Durable delivery and optional Hermes example

- [ ] Implement `src/bancartero/delivery.py` and `tests/test_delivery.py`. Offer atomic event files on a mounted volume or authenticated HTTPS delivery. Use timestamped HMAC over exact bytes, strict destination configuration, no redirects, timeouts and bounded retry backoff. Retain failed items, expose backlog health and restrict storage permissions. Define retention for acknowledged items. Do not discard pending items on expiry or disk pressure.
- [ ] Document at-least-once semantics: retry the same ID; receivers must persist and deduplicate before acknowledging. A transport acknowledgment is not proof of a downstream booking. Simulate receiver failure after persistence, repeated delivery, bad signatures, restart and a full volume.
- [ ] Add `examples/hermes/README.md` and `preview.py`. A script-only job drains the local event directory, validates the schema, deduplicates and prints a masked preview. An optional signed wake signal speeds it up; a timer covers missed signals. Keep the directory authoritative, not the webhook response. Do not mount a profile or Docker socket. Docker loopback is not host loopback.

**Exit:** a synthetic event survives a consumer outage and yields one logical preview after recovery. No budget access, LLM call or public endpoint is needed. Validate the private host route separately before enabling event-driven mode.

### M5 — Docker-only release

- [ ] Finalize `Dockerfile`, `.dockerignore`, `compose.yaml`, `.github/workflows/ci.yml` and `.github/workflows/release.yml`. Use an explicit build allowlist, pinned dependencies, non-root runtime, read-only configuration, mounted secrets, persistent state and no published ports. Keep CI test permissions read-only. Never provide real mail, secrets or budget access to tests.
- [ ] Build the same reviewed commit for `linux/amd64` and `linux/arm64`. Gate each architecture on smoke tests. Compare image output against the expected fixture results, inspect layers and verify notices, clean shutdown and restart with retained state. Document rollback by digest and state backup before migrations.
- [ ] Keep release jobs disabled until owner review. Run the checks below, audit Git history and image contents for sensitive data, and review the format matrix and limitations. Require explicit approval before making either repository or package public. Only approved version tags may push to `ghcr.io/leonardomor/bancartero`; verify the published manifest, digest, visibility and a clean pull. No other registry or distribution artifacts.

**Exit:** installation from a clean machine uses only Docker, Compose and private configuration. A failed publication or unavailable platform is reported as such, not marked released.

## Verification commands

These are planned checks, not a claim that a build or test suite exists yet. Run from the repository root once the corresponding milestone lands.

```sh
uv sync --locked --dev
uv run --locked ruff format --check .
uv run --locked ruff check .
uv run --locked mypy src tests
uv run --locked pytest -q
docker buildx build --load -t bancartero:test .
docker run --rm -i --network none bancartero:test parse < tests/fixtures/bac/purchase.mime
docker compose config --quiet
```

Release blockers: a guessed financial field, silently lost event, changed mailbox flags, exposed sensitive data, missing attribution, an untested advertised format or an unverified image. A release never authorizes access to a user's mailbox or writes to a budget.
