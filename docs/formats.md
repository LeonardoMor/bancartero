# Notice formats

Start each bank parser with a short origin comment. Link to the original file at the exact revision for ports, or identify original Bancartero work for independent parsers.

## BAC Credomatic — card purchases (offline preview)

The initial parser targets the Spanish `Notificación de Transacción` layout. A header claiming one of the configured BAC senders selects the template; it **does not** authenticate the sender. The offline output is never suitable for unattended financial actions.

Coverage is based on synthetic MIME, not an audit of a customer's mailbox. The BAC template adapts [Movo's parser](https://github.com/jbrown230/Movo/blob/4352efcd7063722c6ae268f5d2318bd62d28ec61/web/src/domain/emailParser/templates/bacCard.js). Important differences:

- Use explicit currency and exact positive amounts rather than inferring CRC or rounding a float. Support CRC and USD purchases; no exchange-rate conversion.
- Use the purchase time in Costa Rica, not email receipt time. Do not substitute noon for a missing time. Keep the card suffix separate from merchant text.
- Keep declines out of spending. A refund, reversal, ambiguous layout or unsupported transaction type is not an ordinary purchase.
- Output each row, not just the first purchase. Compare decoded MIME alternatives rather than booking both versions. Conflicting readings require review.

## Not supported yet

Promerica requires a permissioned example of each real layout before any format claim. Other issuers, SINPE, account movements, PDF vouchers, statements and forwarded messages are outside this preview. Do not interpret a missing event as proof that no transaction took place.
