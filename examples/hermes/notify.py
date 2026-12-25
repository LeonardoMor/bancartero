from examples.purchase import read_purchase

purchase = read_purchase()
category = {"Example Market": "Groceries"}.get(purchase["merchant"], "Needs review")
print(f"Demo · {category} · {purchase['currency']} {purchase['amount']}")
