# Notificar una compra con Hermes

[English](README.md) · **Español**

[notify.py](notify.py) asigna las compras de Example Market a la categoría
**Groceries** (supermercado). Si no reconoce el comercio, indica **Needs review**
(requiere revisión). Desde la raíz del repositorio, prueba el [ejemplo](../purchase.json):

```sh
note=$(PYTHONPATH=src uv run --locked python -m examples.hermes.notify < examples/purchase.json)
printf '%s\n' "$note"
# Demo · Groceries · CRC 12450.00
```

Para enviar ese mensaje, configura Hermes y sustituye `CHAT_ID` por el ID de tu chat privado:

```sh
hermes send --to telegram:CHAT_ID "${note:?Run the preview first}"
```

Para leer archivos sin modificarlos y programar revisiones, consulta la
[guía de la bandeja de entrada](inbox.es.md).
