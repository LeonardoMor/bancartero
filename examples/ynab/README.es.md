# Vista previa de una transacción de YNAB

[English](README.md) · **Español**

[preview.py](preview.py) asocia la tarjeta ficticia de BAC terminada en `0000`
con una cuenta de prueba en colones. Imprime el JSON sin conectarse a YNAB.
Ejecuta este comando desde la raíz del repositorio:

```sh
PYTHONPATH=src uv run --locked python -m examples.ynab.preview < examples/purchase.json
```

La compra del [ejemplo](../purchase.json) es de `12450.00` CRC. YNAB expresa
los gastos en milésimas de la unidad monetaria y con signo negativo. Por eso
el JSON contiene `"amount": -12450000`.
