# Agregar un banco

[English](README.md) · **Español**

[Registra el banco](__init__.py) una sola vez y crea un analizador por cada formato de correo:

- [Compra](purchase.py): `Purchase 2026-01-01T12:00-06:00 Market ****1234 USD 12.34`
- [Comprobante](receipt.py): `2026-01-01T12:00|0000000123|1234|Market|CRC 12.34`

Prueba ambos desde la raíz del repositorio:

```sh
uv run --locked pytest -q tests/test_registry.py::test_demo
```

La prueba carga el banco ficticio sin incluirlo en la imagen. Para registrar
otro banco, consulta la [guía de contribución](../../CONTRIBUTING.es.md).
