# Configuration reference

**English** · [Español](configuration.es.md)

[Compose](docker.md) selects services, image and mounts. The application reads no account settings from environment variables. Paths in TOML and CLI arguments are **inside** the container. Keep deployment files outside the checkout. Start with [config.example.toml](../config.example.toml). Unknown TOML keys are errors.

For commands, examples and a host alias, see the [CLI guide](cli.md).

## Offline CLI

- `banks`: list built-in banks and templates.
- `schema`: print the offline JSON Schema; `schema --watch` prints the delivered event schema.
- `parse`: read one RFC email from stdin, emit zero or more unverified JSON lines to stdout. Never feed that output to automatic posting. Disable container logging for sensitive stdin/stdout workflows.

## Combined: `run --config /config.toml`

Choose `--out /out` (Compose service `run`) or `--webhook /webhook.toml` (`run-webhook`). Both services use the `run` command, initialize the configured database on first use and accept `--keep-payloads`. Mount the Gmail inputs, state and one destination. For `--once`, dry runs or `--status` use the standalone commands below.

## Gmail: `watch --config /config.toml`

- `username` (required): Gmail login address.
- `password_file` (required): absolute path to the app password, e.g. `/run/secrets/gmail`. One printable ASCII token without spaces, optional final LF. No password in TOML.
- `database` (required): absolute SQLite path, `/state/events.sqlite` in Compose. Use one database per mailbox.
- `mailbox`: defaults to `[Gmail]/All Mail`. Use the exact server name, not an unread search.
- `interval`: integer seconds, 5–1500, default 1500. IMAP IDLE wakes immediately. This controls renewal and fallback polling, not webhook retries.

Gmail TLS endpoint and authentication policy are fixed. Default first run starts at the **current end** of the mailbox; subsequent starts resume the checkpoint. `--once` checkpoints one scan. `--dry-run --uids FIRST:LAST` instead reports counts for up to 500 inclusive UIDs, no database or delivery. It still reads real mail. See [trust and recovery](watch.md).

## Publisher: `deliver --database /state/events.sqlite`

The standalone publisher requires a checkpoint created by the watcher. For separate containers, [initialize the database before starting the pair](docker.md#optional-two-container-setup).

Choose exactly one: `--out /out` for files, or `--webhook /webhook.toml` for [URL, HMAC secret file, timeout and status filters](webhooks.md). The standalone watcher never reads webhook settings. Add `--status` for pending count or `--follow` for a continuous worker; omit both for one batch. Add `--keep-payloads` to opt into retaining newly finalized payloads in SQLite. See [retention and retries](delivery.md). To change Compose flags, override the selected service’s complete `command` list.

## Host settings

`BANCARTERO_IMAGE` selects the image; default `ghcr.io/leonardomor/bancartero:0.3.0`. Pull explicitly and pin the digest in production. `BANCARTERO_COMPOSE` is optional for the [host wrapper](docker.md#optional-host-command) only. Neither variable contains secrets. Secret files must be regular, owned by the runtime UID and mode 0400 or 0600; private state and output directories must each be mode 0700.
