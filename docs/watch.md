# Read-only Gmail watcher

**English** · [Español](watch.es.md)

`parse`, `schema` and `banks` remain offline. Only `watch` and `run` open IMAP connections. The standalone watcher queues events without forwarding them. `run` adds a publisher. Neither sends email, contacts banks or writes to a budget. There is no inbound listener. Authorize the mailbox separately from image installation.

## Setup

Build the image as in the README. Start with [config.example.toml](../config.example.toml). The only provider is Gmail over certificate-verified TLS at `imap.gmail.com:993`. Use an account that permits IMAP app passwords; OAuth is not implemented. An app password may grant broader access than the watcher uses. Do not put it in configuration, command arguments, an environment variable, a build context or Git.

Prepare a private directory outside the checkout with `config.toml`, `gmail` and an empty `state/`. The image runs as UID/GID 65532; account for user namespace mapping. Mount a regular file containing just the app password (no grouping spaces, optional final LF), owned by the runtime user, mode 0400 or 0600. Give that user exclusive access to `state/` (0700). Protect the volume and backups: SQLite stores plaintext financial information. Do not share one database across watchers.

For one container with delivery, follow the [combined setup](docker.md#optional-services) instead. For two containers, [initialize the checkpoint first](docker.md#optional-two-container-setup). To **watch without delivery** using the local test image, run from this private directory only after approval:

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
- `interval` (5–1500 seconds) defaults to 1500 seconds (25 minutes), leaving a safety margin below the 29 minutes recommended by RFC 2177. With IDLE, a notification wakes the watcher immediately. The interval limits how long it waits before checking for missed changes and renewing IDLE. Without IDLE, the watcher polls at that interval instead.
- A notification does not identify a message. If `UIDNEXT` has not advanced since the last completed scan, the watcher fetches no messages. Only status totals go to stdout; these describe observations, not distinct financial operations.

## Matching a Gmail message to a watcher event

For a separately authorized review, use the same mailbox in read-only mode. Fetch `X-GM-MSGID` (not `Message-ID`, thread ID or IMAP UID). For each candidate row, compute the following with ASCII decimal integers, lowercase hex, a single NUL byte and no newline:

```python
from hashlib import sha256

message_key = sha256(f"gmail:{gmail_message_id}".encode("ascii")).hexdigest()
event_id = sha256(f"{message_key}\0{row_index}".encode("ascii")).hexdigest()
```

`row_index` starts at zero in the original message's event order, including ignored and review rows. Compare the **entire** event ID with the stored receipt. Require exactly one match and recheck UIDVALIDITY and the UID's Gmail ID before `BODY.PEEK`. Never substitute a nearby timestamp, subject, amount, ID prefix or the offline `parse` ID. A match identifies the source, not the trustworthiness, settlement or uniqueness of a transaction. Keep identifiers and message contents private.

## Safety and recovery

Use only a mailbox whose receiving service and all writers you trust. Receiver-added authentication evidence is not independent cryptographic verification. In particular, a party able to import arbitrary messages into the mailbox may forge an entire delivery trace. Sender authentication is not proof of an authorized transaction, ownership, amount, settlement or parser accuracy. Do not book based on sender trust alone.

Exact sender addresses select templates. A domain match alone only labels an unverified `unknown_sender` hold. The watcher skips the body even if the domain passed authentication. No suffix or subdomain matching is used. Marketing mail can also produce holds.

Unknown or failed provenance on a bank candidate yields a hold, not a parsed payload. Message size is capped at 1 MiB; the initial header fetch is limited to 64 KiB. The watcher does not render attachments or follow links. `schema --watch` describes stored events, separately from the offline `schema` contract. IDs for the watcher use Gmail message identity and row position, not amount/date or parser version. Different messages can describe the same movement. The consumer must reconcile those separately.

The receiver policy requires a Gmail inbound `Received` hop after a supported delivery prefix and an adjacent `Authentication-Results: mx.google.com` (optional intervening `Received-SPF`). Require both DKIM `header.i` and DMARC `header.from` passes for the exact sender domain. Additional passing DKIM signatures are allowed in any order, regardless of delivery provider. With multiple signatures, require SPF pass, distinct signing domains and distinct case-sensitive Base64 signature fragments with selectors. A provider signature alone never suffices.

Gmail’s SPF explanation must match `smtp.mailfrom` whether the address is quoted or unquoted. Quoted addresses require the full permitted-sender explanation. Compare local parts case-sensitively and domains and protocol tokens case-insensitively. One exception handles Gmail lowercasing its explanation: the unquoted envelope must match the registered From address ignoring case, the local part must be alphanumeric, and the full explanation must use the lowercase registered address. This exception never applies to tagged return addresses. A failed or malformed extra result still causes a hold. Unsupported forwarding paths, conflicting results, nonmatching subdomains and ambiguous headers can cause holds. Both the preliminary and complete headers must pass. Only line folding may differ, except for `promerica.login.v1`: Gmail replaces two Latin-1 bytes in the preliminary subject with UTF-8 replacement characters. The complete subject must match the exact registered bytes, every other field must agree after unfolding, and the result must be a single ignored login. This exception cannot authorize a transaction. Inconsistent complete messages are held unverified so later notices can proceed; incomplete transport reads still retry. This strict subset may miss legitimate messages. The watcher does not query DNS or verify DKIM signatures itself.

SQLite `checkpoint` holds a source fingerprint, UIDVALIDITY and last scanned UID. `events(event_id, payload)` holds one normalized JSON record per message row. A transaction advances the checkpoint and inserts the rows together. The watcher never overwrites an existing ID. Updating a parser does not reprocess old rows. Login and mailbox rejection stop the process; interrupted connections retry with capped backoff. A persistent malformed response can stall scanning; investigate repeated reconnects rather than skipping data.

If SQLite sidecars survive without their database, the checkpoint is incomplete, or the source or UIDVALIDITY changes, stop and preserve the original state. Check the account and mailbox, compare a bounded dry run against trusted records, then reconcile missing items manually before starting a deliberately new baseline in a separate directory. Never delete state as an automatic recovery step. The watcher never expires pending events. Use `run` or a separate [publisher](delivery.md) to drain the queue. Both delete newly acknowledged payloads by default.
