# Send a purchase notification with Hermes

**English** · [Español](README.es.md)

[notify.py](notify.py) maps Example Market to Groceries. Unknown merchants get
**Needs review**. Preview the [sample](../purchase.json) from the repository root:

```sh
note=$(PYTHONPATH=src uv run --locked python -m examples.hermes.notify < examples/purchase.json)
printf '%s\n' "$note"
# Demo · Groceries · CRC 12450.00
```

To send that preview, configure Hermes and replace `CHAT_ID` with your private chat ID:

```sh
hermes send --to telegram:CHAT_ID "${note:?Run the preview first}"
```

For a read-only file consumer and scheduling, see [Check a Bancartero inbox](inbox.md).
