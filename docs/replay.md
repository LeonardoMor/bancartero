# Testing incoming notices without making purchases

**English** · [Español](replay.es.md)

Run from the repository root with the development environment and OpenSSL CLI.
These commands use fictional notices, not Gmail. Neither the harness nor its
dependencies are shipped in the image.

```sh
PYTHONPATH=src uv run --locked python tests/replay.py --count 499 --duplicate --disconnect 77
PYTHONPATH=src uv run --locked python tests/replay.py --count 5 --mode timed --interval 1 --burst 2
```

Fast mode announces the batch together; timed mode defaults to one arrival per
second. `--burst` sets messages per IDLE notification. `--disconnect` breaks the
first fetch at that replay UID. `--duplicate` repeats the first message with a
new UID and the same Gmail identity. The total including duplicates must be
1–500. A notification can cover many messages and one notice can yield many rows.

The harness uses a temporary TLS certificate and authenticated loopback IMAP.
It runs the watcher against an in-memory SQLite database, checks the checkpoint,
reopens the store, checks for repeat writes or body fetches, validates each event
against the watcher schema and requires row zero for every distinct identity.
It prints aggregate counts, not events. Review counts are not successful parses.
No delivery, budget or messaging integrations run. For actual filesystem and
container restart coverage see [Docker checks](docker.md).

## Optional private acceptance check

Only with separate mailbox-owner authorization, outside CI, on a trusted host
with core dumps disabled and swap disabled or encrypted, replace `--count` with
`--gmail-config /absolute/path/to/config.toml --sender ADDRESS`. Use a private
[watch configuration](watch.md); the configured database is not opened. Repeat
`--sender` for registered addresses. `--per-sender` limits the newest search
hits per address (default 5, maximum 100). Before reading configuration, replay
checks that the planned total including `--duplicate` is at most 500 and that
`--disconnect` is between 1 and that total. It checks the actual count again
after capture. IMAP FROM searches match substrings. If any sampled UID lacks
a single exact From address matching its specific query, capture fails rather
than silently dropping the hit or searching further back. Only recognized
headers enter replay. Only authenticated, size-eligible messages get body fetches.
The capture checks flags before and after, limits selected data to 64 MiB and
disconnects before local playback. A changed flag set fails the check; order does not matter.

Keep mail in process memory only. Never enable protocol tracing, save samples,
submit private output or use real messages as fixtures. Historical mail may
lack current authentication evidence. A replay cannot establish settlement,
prove Gmail push latency or demonstrate downstream consumer behavior.
