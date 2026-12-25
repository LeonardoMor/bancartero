# Add a bank or notice format

**English** · [Español](CONTRIBUTING.es.md)

Start with [the fictional bank](examples/demo/). It has two notices from the same sender so you can see how to distinguish formats without editing the CLI. The example lives outside the runtime package and is not shipped in the image.

**Never send real mail, screenshots, headers, identifiers or credentials**, even in a private issue. Reconstruct the layout with invented values. Use `.invalid` for fictional addresses. If you are contributing on behalf of a bank, share only material you have permission to publish.

## What belongs where?

- **Bank package** (`src/bancartero/banks/<slug>/`): the namespace. Its `__init__.py` identifies the bank, the exact sender addresses it claims and the templates it supports. A sender selects candidates; it does not prove authenticity.
- **Template module** (for example `card.py`): how to recognize this layout, what the notice means, and why a specific message is incomplete, contradictory or not a transaction. A new layout at an existing bank belongs beside its siblings. Do not duplicate a parser for a cosmetic change.
- **Core**: message decoding, routing, reconciliation of plain text and HTML, event IDs and output. Never add a bank-specific branch here. A genuinely new event kind needs a contract discussion before implementation.

## Try it, then add your own

From the repository root, run `uv sync --locked --dev`, then:

```sh
uv run --locked pytest -q tests/test_registry.py
PYTHONPATH=src uv run --locked python -m bancartero banks
```

The tests add `examples/` to the discovery path for the demo cases only. Both messages use `notify@demo.invalid` and the subject `Purchase`. The first parser recognizes a sentence with an offset timestamp, the second a pipe-separated receipt with a local time. See [the input messages and expected outcomes](tests/test_registry.py).

1. Copy `examples/demo/` to `src/bancartero/banks/<slug>/` using a unique lowercase Python package name. Keep only the modules you need. For an existing bank, add a module and include its `TEMPLATE` in the local `BANK.templates` tuple instead.
2. Set `Bank.name` to a unique display name and `senders` to exact lowercase addresses not claimed by any other bank. Add the bank’s own exact lowercase domains to `Bank.domains` in that same registration (see `examples/demo`). Discovery builds both maps automatically. Each listed domain must have a registered sender and belong to just one bank. Omit shared providers, wildcards and parent-domain guesses. Test that a new address on a listed domain yields `unknown_sender` even with a valid purchase body, and that a lookalike domain is ignored. Each `Template.id` must start with the directory name, for example `example.purchase.v1`. Reserve `review` for the router. Declare `kind`, `direction` and the output `shape`. Use `subject` for an exact match or a narrow predicate for variable subjects. Restrict `senders` on templates that use only some of the bank’s addresses, and `can_ignore=True` only for parsers that explicitly recognize ignored outcomes.
3. Implement `parse(text)` for one decoded body. Return `[]` for no match. Return one dictionary per recognized row. For `parsed`, supply the fields for the chosen shape. For `needs_review` or `ignored`, give a short machine-readable `reason` instead of financial fields. Two matching templates mean `ambiguous_template`, not first match wins. Disagreeing MIME representations must never become two purchases.
4. Regenerate the checked-in contract after changing registrations. Do not edit the generated JSON by hand:

```sh
PYTHONPATH=src uv run --locked python -m bancartero schema > schema/event-v1.json
```

Import `NUMBER` and `canonical` from `bancartero.money` instead of defining another money grammar. Capture the complete numeric token as `amount_raw` and use `canonical` for `amount` and comparisons. Use `compact` instead of collapsing numeric spaces. Match currency and field boundaries explicitly. Set `grouping` only for an established template convention. Test [both monetary fields](docs/formats.md#monetary-fields), malformed groups and conflicting evidence. Never include amounts on review or ignored events.

Card shapes require a positive two-decimal amount string, currency and merchant; include `instrument_last4` only where the shape provides it. `offset_card` requires `occurred_at` with `-06:00` and accepts CRC or USD. `local_card` requires an eight-digit reference and local minute precision. `local_receipt` requires CRC, a ten-digit reference and minute-resolution `local_time` without an offset. See [the schema builder](src/bancartero/schema.py). `local_card_seconds` uses seconds and a seven-digit reference. `card_seconds_ref12` and `card_minutes_ref12` use 12-digit references and preserve their respective time precision. `mobile_transfer` (seconds) and `mobile_minutes` (minutes) require a 25-digit reference without an account suffix; callers must resolve the account independently. `account_minutes` requires the suffix and a 25-digit reference; CRC debits also accept `FT` followed by five digits and five uppercase ASCII letters. Both `local_transfer` and `offset_transfer` require `account_last4`, a numeric reference string, currency and amount. `offset_transfer` requires `occurred_at` and permits an explicit `counterparty_account_last4`. `local_transfer` requires `local_time` with seconds and does not allow a counterparty suffix. `named_credit` and `named_accounts` extend `local_transfer` with [transfer details](docs/formats.md#transfer-details). Use `_source_holder` and `_destination_holder` for explicit holders, `_source_name` and `_destination_name` for named parties, and `_concept` for the description. The event builder assembles the roles from these fields and the reported suffixes after MIME comparison. Only use `counterparty_account_last4` where the shape allows it. For a bidirectional notice use `direction="from_row"` and require explicit `credit` or `debit` evidence for each parsed row. Direction describes the account named in the notice, not the mailbox owner.

`local_payment` adds a destination `instrument_last4` to `local_transfer`. `local_service` requires a source account suffix, nine-digit authorization reference, CRC and millisecond local time. `local_cash` carries second-resolution local time without an account or reference. The `notice` shape forbids parsed transactions, even if an alert includes a monetary amount. Never invent a routing key.

## Test before opening a PR

1. Write a fictional success case and check the exact output, including currency, direction, date precision and reference. Include a lookalike from another template and an unrelated sender.
2. Test missing fields, conflicting amounts, declined or reversed transactions, and disagreements between plain text and HTML. Uncertain evidence must not produce a purchase. Do not guess a time zone, substitute a delivery date, convert currency or round a float.
3. Run the [development checks](README.md#development) and rebuild the image. Check `banks` and run a synthetic message through `parse` with networking disabled.
4. Document coverage and limitations in [formats.md](docs/formats.md). Start the module with a short provenance comment. For adapted code, pin the source revision and preserve the required license notices.

Modules are reviewed Python code bundled at build time. Keep them deterministic and offline: no network calls, file writes, mailbox access, attachment execution, logging message bodies or fetching links. Do not install plugins at runtime.
