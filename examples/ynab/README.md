# Preview a YNAB transaction

**English** · [Español](README.es.md)

[preview.py](preview.py) maps the fictional BAC card ending in `0000` to a demo
CRC account. It prints JSON without contacting YNAB. Run from the repository root:

```sh
PYTHONPATH=src uv run --locked python -m examples.ynab.preview < examples/purchase.json
```

The [sample](../purchase.json) spends CRC `12450.00`. YNAB represents outflows
as negative milliunits, so the payload contains `"amount": -12450000`.
