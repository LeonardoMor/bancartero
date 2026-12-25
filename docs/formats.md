# Notice formats

**English** · [Español](formats.es.md)

Start each bank parser with a short origin comment. Link to the original file at the exact revision for ports, or identify original Bancartero work for independent parsers.

## Coverage and currencies

Base new layouts on an observed bank notice or the linked upstream parser.
Use only reconstructed values and label sets in tests. Tests are not evidence
that a bank sends a particular variant. Keep upstream ports when there is no
private sample; do not extend their grammar on that basis.
The lists describe what a successful parse can emit, not settlement or account
ownership. Review-only and ignored notices do not emit an amount or currency.

- CRC only: BAC service, BN incoming transfer, Promerica card, MultiMoney card and Banco Popular mobile.
- CRC or USD: BAC card, SINPE, local transfer, payment and withdrawal; BN voucher; Davivienda account, authorization and card; MultiMoney transfer; BCR card; Banco Popular card, account and incoming SINPE; Wink incoming SINPE.
- No financial output: BAC withdrawal code, BN DTR, Davivienda two-account transfer, BCR SINPE, Wink outgoing SINPE, payment and card; the notices and receipts below.

## Monetary fields

New parsed events include both strings. For example, `CRC 1 234,5` yields `"currency": "CRC", "amount": "1234.50", "amount_raw": "1 234,5"`.

- `amount` is positive, ASCII digits only apart from a decimal point, with exactly two fractional digits. No grouping, sign, exponent or redundant leading zeros. Whole values gain `.00`; a single fractional digit gains a trailing zero. No binary floats, rounding or currency conversion. Use `direction` for the economic direction.
- `amount_raw` is the decoded numeric token, excluding currency and surrounding labels. Keep its punctuation, spacing and fractional precision. For matching MIME alternatives, keep the first alternative's spelling. Conflicting values require review; layouts comparing the entire receipt as private evidence may also hold differences in formatting. Older v1 events may lack this field. Consumers with a bundled, closed schema should update it before reading new events.
- Inputs may have no grouping or use consistent three-digit groups separated by commas, periods, single spaces, non-breaking spaces (U+00A0) or narrow non-breaking spaces (U+202F). A fraction uses a distinct comma or period followed by one or two digits. `1,234.56`, `1.234,56` and `1 234,56` all mean `1234.56`. With just one punctuation mark and three trailing digits, accept grouping only if the template establishes that convention; otherwise require review. Malformed groups, unsupported precision, zero and conflicting evidence are not purchases.

## BAC Credomatic — card purchases (offline preview)

The initial parser targets the Spanish `Notificación de Transacción` layout. A header claiming one of the configured BAC senders selects the template; it **does not** authenticate the sender. The offline output is never suitable for unattended financial actions.

Coverage is based on synthetic MIME, not an audit of a customer's mailbox. `bac.card.v1` adapts [Movo's parser](https://github.com/jbrown230/Movo/blob/4352efcd7063722c6ae268f5d2318bd62d28ec61/web/src/domain/emailParser/templates/bacCard.js). Important differences:

- Use explicit currency and exact positive amounts rather than inferring CRC or rounding a float. Support CRC and USD purchases; no exchange-rate conversion.
- Use the purchase time in Costa Rica, not email receipt time. Do not substitute noon for a missing time. Keep the card suffix separate from merchant text.
- Accept masked AMEX, VISA, MASTER or MASTERCARD labels with or without a colon. Only strip a complete recognized support/legal footer after the final amount. An empty reference on that layout is omitted. Older subscription/preference footers and unknown trailers require review.
- Keep declines out of spending. A refund, reversal, ambiguous layout or unsupported transaction type is not an ordinary purchase.
- Output each row, not just the first purchase. Compare decoded MIME alternatives rather than booking both versions. Conflicting readings require review.

## Transfer details

Since 0.1.1, parsed transfers can include `source`, `destination` and `concept`.
These are optional so older v1 events remain valid. A `holder` is an explicit
`Titular`; `name` is a named sender or recipient, not a claim of ownership.
Greetings are not account labels. A party’s `account_last4` is a string.
The top-level `account_last4` still describes the credited destination or
debited source; `counterparty_account_last4` is the other suffix when present.
Phone numbers are not account numbers. The parser omits free-text details
longer than 200 characters or containing 13 or more digits. Treat all other text as sensitive,
untrusted data. Do not log payloads. Update strict consumers with `schema --watch`
before upgrading the publisher. Existing events are not recomputed.

## BAC Credomatic — transfers

`bac.sinpe.v1` recognizes specific SINPE credit and debit notices. It extends the [Movo SINPE template](https://github.com/jbrown230/Movo/blob/4352efcd7063722c6ae268f5d2318bd62d28ec61/web/src/domain/emailParser/templates/bacSinpe.js). Require explicit debit or credit wording, a reference, an identified account, a positive amount, currency and the source date and time. Preserve the source precision in Costa Rica time. The amount field controls the currency, not a payment description. An explicit supported rejection is `ignored`. This is not a generic SINPE Móvil parser.

`bac.local.v1` recognizes a local electronic transfer to a masked destination account. Its `credit` describes **that destination**, not necessarily the person who received a copy of the email. No debit account is inferred. The local timestamp has no assumed offset. An email about future SINPE application from the same sender is not a local credit and goes to review.

Both templates output `kind: transfer`. SINPE includes the reported suffixes and concept where present. Local credits include the sender name, destination suffix and concept. Do not infer income, spending or a transfer between owned accounts from names, a four-digit suffix or receipt of an email. Consumers need independent account mapping and must reconcile duplicate notices. The parser checks for common contradictory or future wording in free text, not every possible phrasing. A parsed notice is not proof of settlement. Complete IBANs are not output. The bank reference is sensitive. Tests use fictional reconstructions; selected layouts were also checked privately against authorized notices.

## Promerica — CRC card purchase and mobile login

`promerica.card.v1` is an independent implementation checked against one authorized HTML layout. Tests reconstruct the layout with fictional values. The claimed sender `info@promerica.fi.cr` is a routing hint only. The supported layout has a single CRC amount, a masked card, numeric authorization and reference, a merchant and a Spanish date with minute precision.

The exact subject `Tu transacción fue procesada ¡Revisá tu comprobante!`, success heading, detail introduction and ordered receipt fields must match. This template is classified as an outgoing purchase (`parsed`, `card_purchase`, `debit`), not because the notice explicitly states direction. The amount stays positive. `local_time` preserves minute precision without assuming an offset. A refund using the identical template with no distinguishing wording could be misclassified. Other purchase subjects and layouts require review. Unsupported `Monto` currencies, duplicate receipts and detected conflicts suppress receipt fields. Extra amounts are checked heuristically: unfamiliar three-letter codes with whole amounts are checked on standalone lines, not arbitrary prose. No automatic booking.

## BAC Credomatic — payments and cardless withdrawals

- `bac.payment.v1`: a card repayment is one debit from `account_last4` to the card ending in `instrument_last4`, **not** another purchase. Require matching amounts and currencies. Do not infer card ownership or create a second entry from the same receipt.
- `bac.service.v1`: account-funded CRC top-ups and selected service payments. Match the authorization number as `reference`, preserve milliseconds and check the repeated top-up amount or customer/contract identifier. Do not emit provider details, names, phone numbers or contract identifiers. Card-funded bills, unknown trailers and extra payment sections require review; a card alert may also exist for the same bill.
- `bac.code.v1` and `bac.withdrawal.v1`: creating a withdrawal code is not a debit. A confirmed withdrawal reports cash leaving an unspecified account. No account suffix or bank reference is available. A consumer must ask for the source account rather than guessing or treating the event ID as a bank reference.

Times are local as printed, without an inferred offset. Notices cannot establish ownership, authenticity or final settlement.

## Banco Nacional — Voucher Digital

`bn.voucher.v1` adapts [Movo’s template](https://github.com/jbrown230/Movo/blob/4352efcd7063722c6ae268f5d2318bd62d28ec61/web/src/domain/emailParser/templates/bnVoucher.js). Checked against the upstream examples and an authorized sample. Only `bncontacto@bncr.fi.cr` with subject `Voucher Digital` is eligible. This is routing, not authentication.

Require the purchase wording, repeated merchant and timestamp, masked card, numeric authorization and reference, explicit CRC or USD and a recognized footer. Preserve the local minute rather than inventing a time zone. The final country token (`CR` or three letters) is omitted from the merchant; the city is retained. Both the original AM/PM layout and the newer `COMPRA realizada` layout with repeated `HH:MM` use 8- or 12-digit references. Compare the full month with its Spanish or English abbreviation. A scheduled-payment descriptor in the repeated merchant name does not override the explicit purchase wording. Authorization and recipient are not exported. Other operations, including declines and refunds, require review. A purchase voucher is not proof of settlement.

Only `Voucher Digital` is a BN card charge source. Each valid purchase voucher
is a separate card debit, even when merchant, date and amount coincide. Do not
infer a beneficiary from `BN PAR` or reconcile messages. A receipt without a
voucher does not generate a card charge. Transfers are handled separately.

## Banco Nacional — electronic transfers

`bn.transfer.v1` reports an incoming credit only for explicit transfers **to your account**. The static BNCR receipt uses `bncontacto@bncr.fi.cr`; dated receipts use `bncontactodigital@bncr.fi.cr`. The subject time must match the body to the second (legacy 12-hour subjects use month/day, not day/month). Output includes the sender name, destination suffix, concept, reference, local time and an explicit colón amount. Only CRC was confirmed for these incoming transfers. Free-text contradiction checks are heuristic. The notice does not establish settlement or mailbox ownership.

`bn.dtr.v1` recognizes processed SINPE DTR confirmations but emits only `needs_review` / `unclear_direction`: a destination alone does not establish which side to book. Do not count it as another transaction.

## MultiMoney Costa Rica

Original templates for `multimoneycr@multimoney.com`. Preserve local seconds, not the email delivery time. Amounts follow the shared monetary rules above. Do not use the name, narrative or a bank reference as proof of account ownership.

- `multimoney.card.v1`: two CRC Visa purchase layouts (`Compraste con tu multimoney VISA`, `Tu compra fue realizada`). The purchase and total must agree; the installment and due date are not the purchase. These layouts supply neither a card suffix nor a transaction reference. Route separately for account confirmation. Reversals, cancellations, unsupported currencies and conflicting totals are not purchases.
- `multimoney.transfer.v1`: `¡Transferencia Exitosa!` and `Transacción realizada` require CRC/¢ or USD/$, local date and time and a 25-digit reference. Explicit receipts of funds are credits. In the two-account `Notificación de transferencia` layout, a `Concepto` equal to or containing `INVERSIÓN VISTA SMART` identifies a deposit into MultiMoney. Both account currencies must agree with the amount. Two-account credits include both holders, both suffixes and the concept. Other two-account notifications without a stated direction stay in review. Only the explicit real-time debit layout identifies an outgoing transfer; retain the source suffix and concept, not a guessed destination. Mixed currencies and older undated receipts require review.

## Davivienda

The original `davivienda.authorization.v1` template handles `Davivienda Autorizaciones` from `costarica_clientes@davivienda.cr`: the VISA DORA layout with a masked suffix, minute precision and 12-digit reference. Private checks confirmed `Colones` (CRC) and `Dolares US` (USD). The unit determines currency, not merchant text. The CRC descriptor grammar is unchanged. USD descriptors do not require particular punctuation. The full layout and merchant safety checks still apply. The authorization number is compared privately across alternatives. An authorization is not settlement.

The following three templates are based on [Movo’s fictional notices](https://github.com/jbrown230/Movo/tree/4352efcd7063722c6ae268f5d2318bd62d28ec61/tests/fixtures/davivienda-html). Only `bancavirtual@davivienda.cr` routes to these three templates. Subjects select layouts; dated account and purchase subjects must agree with the body date, not the exact notification time. A late notice across midnight requires review. Preserve local seconds, numeric reference and explicit CRC or USD. Private checks of account movements covered both currencies; they did not validate every upstream variant.

- `davivienda.account.v1`: explicit savings-account debit or credit, including interest. Retain Movo’s seven-digit reference and accept the observed six-digit form and single-digit subject hour. An explicit `Pago tarjeta` debit stays in review (`possible_card_repayment`). A SINPE concept alone does not identify the other party or prove ownership. Export only the account suffix, not the concept or customer name.
- `davivienda.card.v1`: the merchant, location, authorization, masked card, reference and amount layout used for purchases. Export merchant and card suffix, not location or authorization. Free-text status checks are heuristic; the notice does not prove settlement.
- `davivienda.transfer.v1`: two-account transfer receipts yield `needs_review` / `unclear_direction` only. Unlike Movo, do not infer ownership from matching names or book another credit from the destination alone.

Other layouts (including login, device-change and cardless withdrawal notices) do not produce parsed movements.

## BCR, Banco Popular and Wink

The starting point was [Movo’s fictional examples](https://github.com/jbrown230/Movo/tree/4352efcd7063722c6ae268f5d2318bd62d28ec61/tests/fixtures). The additional private checks below were read-only. No sample establishes sender authenticity, settlement or general coverage.

### Banco de Costa Rica

- `bcr.card.v1`: approved CRC/USD rows carry a reference, merchant, card suffix and local seconds. Keep each row separately, including equal amounts. Explicit declines are ignored; unsupported currencies and unsafe rows require review. Approved purchases and mixed tables were tested with fictional examples; the private check was a decline only.
- `bcr.sinpe.v1`: review only. The example mobile notices omit currency. Do not infer CRC from the service name.

### Banco Popular

- `popular.card.v1`: selected Visa credit alerts in CRC or USD. Preserve local minutes and the merchant descriptor including location. Sender/subject combinations, card wording and support footers are restricted. Older notices and debit card alerts outside those layouts require review.
- `popular.account.v1`: explicit account credits and debits with a masked suffix, local minutes and a 25-digit numeric reference. CRC debits also accept `FT` followed by five digits and five uppercase ASCII letters. Other references require review. Selected card and account alerts were privately checked.
- `popular.sinpe.v1`: applied incoming credit to the masked destination. `popular.mobile.v1`: applied outgoing CRC mobile debit with matching summary and detail and zero commission. There is no account suffix on the mobile debit; do not route by phone. Both SINPE layouts preserve the origin and destination names and description (`concept`), including bank truncation or underscores. The incoming layout also supplies both account suffixes. These layouts are fixture-tested. Generic DTR and attachment-only notices remain unparsed: an account alert may describe the same funds. Reconcile before booking.

### Wink (fictional examples only)

`wink.sinpe_received.v1` requires explicit currency, receipt number and matching subject/body time. No account identifier is supplied. `wink.sinpe_sent.v1` and `wink.payment.v1` require review because the body lacks transaction time; `wink.card.v1` requires review because the example omits currency. Do not substitute email delivery time, a default account or a default currency.

## Not supported yet

Other issuers, other transfer formats, generic account movements, PDF vouchers, statements and forwarded messages are outside this preview. Do not interpret a missing event as proof that no transaction took place.

## Non-posting notices and receipts

These Bancartero classifiers use sender, subject and body markers checked in
an authorized sample. They do not produce a movement or expose financial
fields. `ignored` means no separate transaction to record, not that an alert is unimportant.

- `promerica.login.v1`: ignore only the exact login subject with a successful
  mobile sign-in, device, channel and date/time markers. The legacy subject
  is matched by its original Latin-1 bytes, not by replacement characters.
- BAC, BN, Davivienda and Banco Popular: logins. Also BN statements and
  Davivienda and Banco Popular security changes. Matching transaction labels
  or currency indicators can prevent an ignore. These are layout checks, not
  a general classifier of free text.
- BN service payments: ignore recognized receipts, with or without a card
  marker or a matching voucher. Compare visible text across alternatives,
  rendering literal HTML tables in the plain part before comparison.
- BAC rewards redemptions do not establish that a credit posted and stay in review.
- MultiMoney maintenance, restoration, data updates and exchange-rate
  comparisons stay in review. Quotes are not purchases or currency conversions.

Compare decoded alternatives privately. Differences can result in
`conflicting_bodies` even for a recognized notice. This includes different
visible payment values and the observed MultiMoney notice discrepancies.
