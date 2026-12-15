# Notice formats

Start each bank parser with a short origin comment. Link to the original file at the exact revision for ports, or identify original Bancartero work for independent parsers.

## BAC Credomatic — card purchases (offline preview)

The initial parser targets the Spanish `Notificación de Transacción` layout. A header claiming one of the configured BAC senders selects the template; it **does not** authenticate the sender. The offline output is never suitable for unattended financial actions.

Coverage is based on synthetic MIME, not an audit of a customer's mailbox. The BAC template adapts [Movo's parser](https://github.com/jbrown230/Movo/blob/4352efcd7063722c6ae268f5d2318bd62d28ec61/web/src/domain/emailParser/templates/bacCard.js). Important differences:

- Use explicit currency and exact positive amounts rather than inferring CRC or rounding a float. Support CRC and USD purchases; no exchange-rate conversion.
- Use the purchase time in Costa Rica, not email receipt time. Do not substitute noon for a missing time. Keep the card suffix separate from merchant text.
- Keep declines out of spending. A refund, reversal, ambiguous layout or unsupported transaction type is not an ordinary purchase.
- Output each row, not just the first purchase. Compare decoded MIME alternatives rather than booking both versions. Conflicting readings require review.

## Promerica — CRC card purchase

`promerica.card.v1` is an independent implementation checked against one authorized HTML layout. Tests reconstruct the layout with fictional values. The claimed sender `info@promerica.fi.cr` is a routing hint only. The supported layout has a single CRC amount, a masked card, numeric authorization and reference, a merchant and a Spanish date with minute precision.

The exact subject `Tu transacción fue procesada ¡Revisá tu comprobante!`, success heading, detail introduction and ordered receipt fields must match. This template is classified as an outgoing purchase (`parsed`, `card_purchase`, `debit`), not because the notice explicitly states direction. The amount stays positive. `local_time` preserves minute precision without assuming an offset. A refund using the identical template with no distinguishing wording could be misclassified. Other subjects and layouts require review. Unsupported `Monto` currencies, duplicate receipts and detected conflicts suppress receipt fields. Extra amounts are checked heuristically: unfamiliar three-letter codes with whole amounts are checked on standalone lines, not arbitrary prose. No automatic booking.

## Not supported yet

Other issuers, SINPE, account movements, PDF vouchers, statements and forwarded messages are outside this preview. Do not interpret a missing event as proof that no transaction took place.
