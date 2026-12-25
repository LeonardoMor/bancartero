# Bancartero CLI

**English** · [Español](cli.es.md)

Bancartero runs in Docker. You don't need Python or a Gmail account to try it.
From the repository root, [pull the image or build this checkout](docker.md), then run:

```sh
docker compose run --rm -T offline --help
docker compose run --rm -T offline parse < tests/fixtures/bac/purchase.mime
```

The second command prints the [README purchase](../README.md#what-bancartero-returns).
The shell opens the file on the host; Docker receives only its contents.

## Use `bancartero` on the host

Choose one way to expose the [Docker wrapper](../scripts/bancartero). Neither
installs a daemon, pulls an image or grants Docker access.

**On your PATH** (also works in scripts), from the repository root:

```sh
mkdir -p "$HOME/.local/bin"
install -m 0755 scripts/bancartero "$HOME/.local/bin/bancartero"
export PATH="$HOME/.local/bin:$PATH"
```

**Or use an alias** in Bash or Zsh. Adjust the checkout path:

```sh
alias bancartero='"$HOME/Projects/bancartero/scripts/bancartero"'
```

Keep the `export PATH` line (if needed) or the alias in `~/.bashrc` or `~/.zshrc`.
Open a new shell and check `command -v bancartero` and `bancartero --help`.
To use a local build, export `BANCARTERO_IMAGE=bancartero:test` after building it.
Help text comes from the selected image, not the wrapper.

## Offline commands

```sh
bancartero banks                      # List banks and template IDs
bancartero parse < notice.eml          # Read one raw email, up to 1 MiB
bancartero schema                     # JSON Schema for parse output
bancartero schema --watch             # JSON Schema for delivered events
```

`parse` prints one JSON line per event. Unrelated mail can produce no lines.
Keep output private. Offline events are `unverified`, even when `status` is `parsed`.
Exit `0` means processed, `1` means failure and `2` means invalid arguments.

Use `schema --watch` for files and webhooks. It rejects `unverified` events
unless their status is `needs_review`.

## Gmail and delivery

Complete [Compose setup](docker.md#optional-services) first. The wrapper uses
`./compose.yaml` by default. To work from anywhere, point it at **your trusted
private project** on the host:

```sh
export BANCARTERO_COMPOSE="$HOME/.config/bancartero/compose.yaml"
```

Paths in the commands below are **inside the container**. For help without
mounting credentials, use `docker compose run --rm -T offline run --help` from
the checkout. Replace `run` after `offline` with any command.

**Continuous service:** choose one of these foreground commands, not both.
Don't start another watcher or publisher alongside an existing service.
A new database starts at the current end of Gmail. Restarts resume the checkpoint.

```sh
bancartero run --config /config.toml --out /out
# Or send signed webhooks instead of writing files:
bancartero run --config /config.toml --webhook /webhook.toml
```

**Separate workers:** use these instead of `run` when you need to control each step.

- `watch --config /config.toml` queues without delivering. Add `--once` for a single
  scan, including [initialization](docker.md#optional-two-container-setup). Instead,
  `--dry-run --uids 1:50` reads real mail but reports only counts, without saving
  state. The range is inclusive, up to 500 UIDs.
- `deliver --database /state/events.sqlite --out /out` publishes up to 100 queued
  events. Use `--webhook /webhook.toml` instead of `--out /out` for signed POSTs.
  Add `--follow` to keep publishing or `--status` to count pending events without sending.
- `bancartero status` is a **wrapper-only** shortcut for file delivery status.
  For webhooks use `bancartero deliver --database /state/events.sqlite --webhook /webhook.toml --status`.

Both `run` and `deliver` remove acknowledged payloads from SQLite by default.
Use `--keep-payloads` to retain them. See [queue and retries](delivery.md),
[webhooks](webhooks.md) and [configuration](configuration.md).
