# Add a bank parser

**English** · [Español](README.es.md)

[Register the bank](__init__.py) once, then give each email layout its own parser:

- [Purchase](purchase.py): `Purchase 2026-01-01T12:00-06:00 Market ****1234 USD 12.34`
- [Receipt](receipt.py): `2026-01-01T12:00|0000000123|1234|Market|CRC 12.34`

Run both from the repository root:

```sh
uv run --locked pytest -q tests/test_registry.py::test_demo
```

The test loads the fictional bank without adding it to the image. See the
[contribution guide](../../CONTRIBUTING.md) to register your own.
