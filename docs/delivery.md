# Delivery queue

**English** · [Español](delivery.es.md)

The watcher in `run` or `watch` commits the mailbox position and its events together in SQLite. Offline `parse` and historical dry runs never enqueue records.

Run **one publisher per database**. In [Compose](docker.md#optional-services) `run` writes JSON files and `run-webhook` sends [signed webhooks](webhooks.md). Both initialize a new queue before starting continuous delivery equivalent to `deliver --follow`. For [separate containers](docker.md#optional-two-container-setup), finish the one-time watcher scan before starting `watch` and one standalone publisher (`deliver` or `webhook`). The database tracks published IDs once for the whole queue, not per destination.

By default `deliver` processes up to 100 rows and exits. `--follow` drains batches continuously, checking every five seconds when idle. An unavailable output or failed POST stops the batch at the failed event; subsequent rows wait. The worker retries with exponential backoff (5 to 300 seconds); per-event delay is persisted, with an immediate attempt on restart. An invalid configuration, broken checkpoint or conflicting file requires operator attention. Use `--status` instead of `--follow` to count pending rows without sending anything. An exclusive lock on the state directory prevents overlapping publishers, including during backoff. Use one queue per directory.

## Acknowledgment and retention

- Files: acknowledgment means the final JSON file is durable in the output directory, **not** that it has been consumed. Give the consumer only this directory, never the queue volume. Keep the file until the consumer commits it.
- Webhooks: acknowledge with HTTP 2xx **only after durable acceptance**. Redirects and errors leave the event pending. A status excluded by explicit policy is counted as `filtered`, not posted, and finalized like a success. Changing filters does not requeue it.
- After acknowledgment, a single SQLite transaction records the ID, clears retry state and deletes the queued JSON by default. Use `--keep-payloads` on the publisher to retain newly finalized JSON indefinitely. This does not expire previously retained rows, old preview archives, backups or published files. SQLite secure deletion is not a guarantee of physical erasure.
- The mailbox checkpoint and ID ledger persist. A replayed Gmail row cannot reinsert a deleted payload. The ledger grows with distinct events; monitor volumes and back up state and consumer data together. Replacing the destination does **not** republish old IDs.

## Run one batch

Use an initialized database with no other publisher running. The standalone publisher does not create a mailbox checkpoint.

Create **one persistent output directory per database**, `out/` beside `state/`, outside the checkout. Both must be real, separate directories owned by the runtime UID (default 65532), mode 0700. Use trusted local Linux volumes supporting SQLite locks, hard links and file and directory `fsync`. Never give consumers the state or secrets mounts. Keep backups private: events contain plaintext financial data.

From the private parent directory, using the local image built in the README, for file delivery:

```sh
docker run --rm --network none --read-only --cap-drop ALL --security-opt no-new-privileges \
  --mount type=bind,src="$PWD/state",dst=/state \
  --mount type=bind,src="$PWD/out",dst=/out \
  bancartero:test deliver --database /state/events.sqlite --out /out --status
```

`--status` reports `pending` (not yet published). Remove it to publish, including **all previously unpublished history** on first use. Success reports `published` for this batch and `pending` at the time of the final count. Repeat while pending, then schedule periodically without overlapping runs. Monitor the output file count separately: zero pending does not mean a consumer has finished.

## Consumer contract

- Scan at startup and periodically, even if using filesystem notifications. Only read regular, non-symlink files named `[0-9a-f]{64}.json`. Ignore hidden staging files. Each final file is mode 0600 and contains one UTF-8 JSON object followed by LF. Run a trusted consumer under the same mapped UID with access only to the output volume.
- Validate against the producing version’s `schema --watch` output, require `event_id` to match the filename stem and treat all values as untrusted data. Never execute fields or interpret them as instructions. No ordering guarantee. Route `needs_review` separately; `ignored` is not spending. Even a `verified` and `parsed` event proves neither settlement nor account ownership.
- Persist the event and its unique `event_id` together in durable storage **before** removing the file. On replay, compare with the stored record; acknowledge an identical duplicate without repeating the side effect. Stop on conflicting data. A distinct notice about the same bank operation may have another ID. Use separate business-level reconciliation.
- Removal acknowledges consumption locally. A downstream write needs its own idempotency or reconciliation. Publication is not proof of consumption or a successful booking.

## Failures

Publication is at least once. The publisher syncs a private temporary file, links it into place without overwriting, syncs the directory and then records the ID in SQLite. A crash between publication and recording may replay an ID. An identical final file is accepted; conflicting files stop delivery. A consumer that is offline can return later and scan the volume.

On nonzero exit, earlier files may already have been published. Preserve state and output, check permissions, conflicts and free space, then retry. Alert on repeated failures. A hard kill can leave hidden `.bancartero-*` files; inspect and remove only confirmed abandoned staging files with the publisher stopped. Never discard pending records to free space.
