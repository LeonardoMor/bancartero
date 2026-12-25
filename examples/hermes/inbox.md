# Check a Bancartero inbox with Hermes

**English** · [Español](inbox.es.md)

Start with [dry_run.py](dry_run.py). It counts files by watcher status, never
removes them and has no financial API or model calls. Repeated runs count the
same files. The optional [skill](../../skills/bancartero/SKILL.md) guides an
operator; it is **not** the scheduled consumer.

## File handoff

On the producer, follow [Compose setup](../../docs/docker.md). From its private
Compose directory, export the contract from the **same image** that wrote the
events. Do not substitute the offline `parse` schema.

```sh
umask 077
docker compose run --rm -T offline schema --watch > watch.json
```

After authorizing mail and checking the backlog, `docker compose up -d run`
runs the watcher and file publisher in one container. Pending events may be delivered immediately.
Give the reader only `watch.json` and a read-only view of `out/`, **not** the
parent, Docker socket, mail secrets or SQLite state. Use the same mapped UID,
a trusted private directory (0700) and regular event files (0600). Enforce
isolation with mounts or a sandbox; a Hermes profile alone is not a sandbox.

## Run once, then schedule

Use a private reader directory, here `/srv/bancartero-reader`, with `watch.json`
and `out/` as above. Start with a separate empty or synthetic inbox. From the
checkout, on the reader host with Python 3.14:

```sh
umask 077
reader=/srv/bancartero-reader
cp examples/hermes/dry_run.py "$reader/"
python3.14 -m venv "$reader/venv"
"$reader/venv/bin/python" -m pip install 'jsonschema>=4,<5'
"$reader/venv/bin/python" -I "$reader/dry_run.py" "$reader/out" "$reader/watch.json"
```

An empty inbox gives `{"parsed": 0, "needs_review": 0, "ignored": 0}`.
The scan ignores non-event names, including staging files. An unsafe final
file, invalid event or ID mismatch fails the run without printing any payload.
For a fictional purchase and rejection cases, run
`uv run --locked pytest -q tests/test_hermes_skill.py` in the development checkout.

For an existing Hermes profile (example: `v`), place this **file** at
`~/.hermes/profiles/v/scripts/bancartero.sh` (adjust for a custom profile home).
Use a private scripts directory and mode 0700 for the wrapper. Adjust the
absolute reader path in both places; cron doesn't take arguments in `--script`.

```bash
#!/usr/bin/env bash
reader=/srv/bancartero-reader
exec "$reader/venv/bin/python" -I "$reader/dry_run.py" "$reader/out" "$reader/watch.json"
```

With the profile's gateway scheduler running, check for an existing job before
creating one. Use [script-only cron](https://hermes-agent.nousresearch.com/docs/user-guide/features/cron)
with local delivery so only aggregate results go to local job history:

```sh
hermes -p v cron status
hermes -p v cron list
hermes -p v cron create 'every 5m' --name bancartero-check --no-agent --script bancartero.sh --deliver local
hermes -p v cron list
```

Use `hermes -p v cron run JOB_ID` with the returned ID and compare the local
result with the manual count on an unchanged inbox. Pause with
`hermes -p v cron pause JOB_ID`. Monitor failures and disk use; this example
rescans the entire inbox and **never acknowledges delivery**. For interactive
guidance, copy `skills/bancartero/SKILL.md` into the selected profile's
`skills/bancartero/` and verify with `hermes -p v skills list`. Don't pass
events, validator errors or credentials to chat or logs.

Before replacing the example with a private importer, follow the
[consumer contract](../../docs/delivery.md) and the skill's account, category,
replay and YNAB checks. Test with writes disabled and obtain separate approval.

## Authenticated webhook instead

Use [`run-webhook`](../../docs/webhooks.md) **instead of** `run`;
they share a delivery ledger, so running both does not broadcast to both.
Use a private HTTPS receiver with a shared secret. Before parsing, compare
`X-Hub-Signature-256` in constant time against `sha256=` plus the lowercase hex
HMAC-SHA256 of the exact body **including the final LF**. Validate the watcher
event, require `Idempotency-Key` to equal `event_id`, and durably store or
confirm an identical replay before returning 2xx. Reject conflicting replays.
A Hermes gateway 2xx alone does **not** guarantee durable storage or processing.
Use only a payload-free wake-up after storage and keep a periodic recovery scan;
don't send financial JSON to an agent prompt.
