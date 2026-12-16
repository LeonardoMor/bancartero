# Read-only Gmail watcher — private preview

`parse`, `schema` and `banks` remain offline. Only `watch` opens an IMAP connection. It does not send email, contact banks, forward events or write to a budget. There is no inbound listener. Gmail compatibility needs a separately authorized live smoke test before deployment.

## Setup

Build the image as in the README. Start with [config.example.toml](../config.example.toml). The only provider is Gmail over certificate-verified TLS at `imap.gmail.com:993`. Use an account that permits IMAP app passwords; OAuth is not implemented. An app password may grant broader access than the watcher uses. Do not put it in configuration, command arguments, an environment variable, a build context or Git.

Prepare a private directory outside the checkout with `config.toml`, `gmail` and an empty `state/`. The image runs as UID/GID 65532; account for user namespace mapping. Mount a regular file containing just the app password (no grouping spaces, optional final LF), owned by the runtime user, mode 0400 or 0600. Give that user exclusive access to `state/` (0700). Protect the volume and backups: SQLite stores plaintext financial information. Do not share one database across watchers.

From this private directory, **only after approval**, run:

```sh
docker run --rm --read-only --cap-drop ALL --security-opt no-new-privileges \
  --mount type=bind,src="$PWD/config.toml",dst=/config.toml,readonly \
  --mount type=bind,src="$PWD/gmail",dst=/run/secrets/gmail,readonly \
  --mount type=bind,src="$PWD/state",dst=/state \
  bancartero:test watch --config /config.toml
```

- Default: start at the current mailbox end on first successful initialization, catch up from the saved UID on later connections, then use bounded IDLE or periodic polling. Select the exact mailbox name; `[Gmail]/All Mail` avoids an unread-only or label-only filter. A localized mailbox may require a different name. Deleted mail and mail outside the selected mailbox cannot be recovered from it.
- Append `--once` to checkpoint one scan and exit. On an empty state this establishes a baseline, **not** a historical import. Preserve that state on subsequent runs.
- Append `--dry-run --uids 101:110` instead to inspect an explicit inclusive range of at most 500 mailbox UIDs, not sequence numbers or Gmail web IDs. This connects and reads mail but never opens the database. It reports counts only. Do not assume UID numbers survive a mailbox reset.
- `interval` is the IDLE renewal / polling interval in seconds, 5–1500. A notification is a wake-up, not a message identity. A missed wake-up is covered by the next scan. Only status totals go to stdout; these describe observations, not distinct financial operations.

## Safety and recovery

Use only a mailbox whose receiving service and all writers you trust. Receiver-added authentication evidence is not independent cryptographic verification. In particular, a party able to import arbitrary messages into the mailbox may forge an entire delivery trace. Sender authentication is not proof of an authorized transaction, ownership, amount, settlement or parser accuracy. Do not automate bookings from this preview.

Unknown or failed provenance on a bank candidate yields a hold, not a parsed payload. Message size is capped at 1 MiB; the initial header fetch is limited to 64 KiB. The watcher does not render attachments or follow links. `schema --watch` describes stored events, separately from the offline `schema` contract. IDs for the watcher use Gmail message identity and row position, not amount/date or parser version. Different messages can describe the same movement. The consumer must reconcile those separately.

The receiver policy requires a Gmail inbound `Received` hop after a supported delivery prefix and an adjacent `Authentication-Results: mx.google.com` (optional intervening `Received-SPF`). Require both DKIM `header.i` and DMARC `header.from` passes for the exact sender domain. Extra results, unsupported forwarding paths, nonmatching subdomains and ambiguous headers can cause holds. This strict subset may miss legitimate messages. The watcher does not query DNS or verify DKIM signatures itself.

SQLite `checkpoint` holds a source fingerprint, UIDVALIDITY and last scanned UID. `events(event_id, payload)` holds one normalized JSON record per message row. A transaction advances the checkpoint and inserts the rows together. The watcher never overwrites an existing ID. Updating a parser does not reprocess old rows. Login and mailbox rejection stop the process; interrupted connections retry with capped backoff. A persistent malformed response can stall scanning; investigate repeated reconnects rather than skipping data.

If SQLite sidecars survive without their database, the checkpoint is incomplete, or the source or UIDVALIDITY changes, stop and preserve the original state. Check the account and mailbox, compare a bounded dry run against trusted records, then reconcile missing items manually before starting a deliberately new baseline in a separate directory. Never delete state as an automatic recovery step. The watcher never expires events. Run [file delivery](delivery.md) separately; monitor disk space.
