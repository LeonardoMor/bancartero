# Local event delivery

`deliver` reads an existing [watcher](watch.md) database and publishes up to 100 events per invocation. It needs neither mailbox credentials nor a network. It does not run automatically. Offline `parse` and historical dry runs never enqueue records.

## Run one batch

Use one publisher and **one persistent output directory per database**. Create `out/` beside `state/`, outside the checkout. Both must be real, separate directories owned by the runtime UID (default 65532), mode 0700. Use trusted local Linux volumes supporting SQLite locks, hard links and file and directory `fsync`. Never give consumers the state or secrets mounts. Keep backups private: events contain plaintext financial data.

From the private parent directory, using the local image built in the README:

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

## Failures and retention

Publication is at least once. The publisher syncs a private temporary file, links it into place without overwriting, syncs the directory and then records the ID in SQLite. A crash between publication and recording may replay an ID. An identical final file is accepted; conflicting files stop delivery. A consumer that is offline can return later and scan the volume.

On nonzero exit, earlier files may already have been published. Preserve state and output, check permissions, conflicts and free space, then retry with capped backoff (for example 5 seconds doubling up to 5 minutes). Alert on repeated failures. A hard kill can leave hidden `.bancartero-*` files; inspect and remove only confirmed abandoned staging files with the publisher stopped.

There is no automatic expiry. SQLite retains events and published IDs; final files remain until the consumer removes them. Monitor both volumes. Never discard pending records to free space. Back up the database consistently with the output and consumer records. The ledger tracks IDs, not destinations: changing or losing the output volume does **not** republish recorded files. Restore and reconcile before resuming. Do not share the output directory with untrusted writers.
