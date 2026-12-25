import json
from datetime import datetime
from decimal import Decimal

from examples.purchase import read_purchase

purchase = read_purchase()
if purchase["currency"] != "CRC" or purchase["instrument_last4"] != "0000":
    raise SystemExit("No matching demo account")

amount = Decimal(purchase["amount"]) * 1000  # YNAB uses milliunits.
if amount > 2**63 or len(purchase["merchant"]) > 200:
    raise SystemExit("Purchase exceeds YNAB limits")

transaction = {
    "account_id": "00000000-0000-4000-8000-000000000001",
    "date": datetime.fromisoformat(purchase["occurred_at"]).date().isoformat(),
    "amount": -int(amount),
    "payee_name": purchase["merchant"],
    "cleared": "uncleared",
    "approved": False,
}
print(json.dumps({"transaction": transaction}, indent=2))
