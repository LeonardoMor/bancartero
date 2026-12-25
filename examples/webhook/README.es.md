# Verificar un webhook firmado

[English](README.md) · **Español**

[receive.py](receive.py) verifica la firma sobre los **bytes originales**, incluido
el salto de línea final. Solo entonces valida el JSON y comprueba que
`Idempotency-Key` coincida con `event_id`.

Desde la raíz del repositorio, envía el [ejemplo](../purchase.json) a un servidor
de prueba local y verifica el POST recibido. La prueba también comprueba que se
rechacen un cuerpo sin el salto de línea final y un ID modificado:

```sh
uv run --locked pytest -q tests/test_webhook.py::test_example_receiver
```

Esta prueba cubre la verificación, no la persistencia. Un [receptor en producción](../../docs/webhooks.es.md#receiver-contract)
debe guardar el evento y evitar duplicados antes de responder con `2xx`.
