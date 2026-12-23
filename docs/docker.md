# Docker Compose and rollback

Use Linux, Docker Engine and Compose v2 or later. No host Python is needed for Bancartero. From the directory containing [compose.yaml](../compose.yaml):

```sh
docker pull ghcr.io/leonardomor/bancartero:0.2.0
docker compose --profile '*' config --quiet
docker compose run --rm -T offline banks
```

Pin `BANCARTERO_IMAGE` to the verified `ghcr.io/leonardomor/bancartero@sha256:…` manifest digest for production. To use a reviewed local build instead:

```sh
export BANCARTERO_IMAGE=bancartero:test
docker buildx build --check .
docker buildx build --load -t "$BANCARTERO_IMAGE" .
docker compose run --rm -T offline parse < tests/fixtures/bac/purchase.mime
```

Expect `Example Market`, `12450.00` CRC and `unverified`. The default service lists banks and exits. No inbound ports. Compose drops capabilities, disables privilege escalation, uses a read-only root and never pulls implicitly. The image uses UID:GID `65532:65532`; use a Compose `user` override on every service using the same files if your local file consumer needs another non-root UID. Do not replace an image tag while a job is running.

## Optional services

For continuous monitoring and delivery, **run one container**. Copy `compose.yaml` to a private directory outside the checkout. Prepare [config.toml](../config.example.toml), `gmail` and persistent `state/` beside it using the [configuration reference](configuration.md). Mounts fail if sources are missing. Run the commands below from that directory. Naming a service activates its profile; never start all profiles together.

Authorize mailbox access and review the [handoff contract](delivery.md) first. On first use the combined service creates the database and commits a checkpoint at the current end of the mailbox before starting delivery. It skips existing mail. No separate initialization command is needed. An existing database resumes at its checkpoint and **may immediately deliver the entire backlog**, even during an IMAP outage.

Choose **one** service per database:

- **JSON files:** Create persistent `out/` and run `docker compose up -d run`. Give consumers access only to `out/`. Rescan on startup and periodically even with file notifications. Example: [Hermes](../examples/hermes/README.md).
- **Signed webhooks:** Prepare `webhook.toml` and the `webhook` key file and run `docker compose up -d run-webhook`. See [signed POST](webhooks.md).

Check `docker compose ps -a`. The container runs `run --config /config.toml` with one destination. Its two threads watch Gmail and deliver queued events using separate SQLite connections. They retry independently. A fatal error stops the service. The example has no automatic restart policy.

Stop with `docker compose stop run` or `docker compose stop run-webhook`; SIGINT/SIGTERM exit 130 is expected. Allow time for the current delivery and IMAP logout. Increase the example’s `stop_grace_period` (75 seconds) for slow receivers or long webhook timeouts. The socket timeout is not a total request deadline. If Docker kills the process before it records the acknowledgment, the receiver may see the same event again.

**Switching from two containers:** Stop the old publisher and watcher before starting the combined service. Keep the same mailbox, `state/`, destination and retention settings. No database conversion or historical rescan is needed. Check the queue with `docker compose run --rm -T deliver deliver --database /state/events.sqlite --out /out --status` (for webhooks use `webhook deliver --database /state/events.sqlite --webhook /webhook.toml --status` after `-T`). Never run two watchers or two publishers for the same state.

## Optional two-container setup

Use this **instead of** the combined service to isolate credentials. Only `watch` mounts the Gmail inputs. The separate publisher mounts the output directory or webhook credentials. Both containers share `state/`.

**Before starting the pair for the first time**, prepare the same files as above, stop any existing watcher and publisher, and run:

```sh
docker compose run --rm -T watch watch --config /config.toml --once
```

Wait for exit `0`. The temporary container establishes the checkpoint on a new database or scans from the saved checkpoint on an existing one. It does not deliver. If it fails, [check the state](watch.md#safety-and-recovery) before proceeding. Starting both containers on an empty directory can leave the publisher stopped because the checkpoint is not ready.

Then choose one pairing:

- Files: `docker compose up -d watch deliver` (the publisher has no network access).
- Signed webhooks: `docker compose up -d watch webhook`.

Verify both services are running with `docker compose ps -a`. Both publisher services use `deliver --follow`. For a single batch, see [delivery](delivery.md#run-one-batch).

## Optional host command

Pulling the image does not install host files. To opt in on a Docker-enabled Linux host:

```sh
sudo install -m 0755 scripts/bancartero /usr/local/bin/bancartero
bancartero banks
bancartero schema --watch
bancartero parse < tests/fixtures/bac/purchase.mime
```

Offline commands use Docker directly with no mounts or network. `run`, `watch` and `deliver` forward container arguments via Compose. `status` counts pending file deliveries. For those commands set `BANCARTERO_COMPOSE` to the absolute path of a trusted Compose file or run from that project directory. The wrapper does not elevate privileges. Run only as an authorized Docker user. Do not run a second watcher alongside a service.

## Upgrade and recovery

Stop the combined service, or stop the standalone publisher and then the watcher. Pause consumers and confirm no process is using the volumes. Record the exact image ID, configuration version and consumer checkpoint. Before a migration, back up the **entire** state directory including any SQLite sidecars, output and consumer state together. Preserve modes and owners, encrypt backups, and verify a restore into separate private directories. Keep the previous image available locally. Do not migrate the only copy.

To roll back, stop all writers again. Preserve the failed state separately. Use the earlier compatible image and configuration; restore a matched backup if the schema changed. For a registry release, explicitly pull the previous verified `ghcr.io/leonardomor/bancartero@sha256:…` digest and set `BANCARTERO_IMAGE` to that full reference. For a local build, tag the saved image ID with a distinct local tag and set the variable to that tag. Run the offline fixture first. Reconcile missing mail, file deliveries and downstream effects before resuming; a restored checkpoint can replay notices. Never reset continuity to silence an error.

## Release gate

CI builds the same checkout separately for Linux AMD64 and ARM64 (emulated via QEMU on disposable runners). It checks the image architecture, runtime UID, Compose restrictions, bank registry, both schemas, fixture output and license files. A failed or skipped architecture blocks release. CI is read-only. A tag alone publishes nothing. For this release only, after green master CI and approval, sign the annotated tag `v0.2.0` at that commit using a registered owner SSH signing key and manually dispatch `release.yml` from master with `revision` equal to the full SHA. The publish job alone receives package write access. Check both clean pull jobs and verify anonymous access separately; package visibility is independent of source visibility.

Run the same gate from the checkout against a local build (use `arm64` on ARM):

```sh
PYTHONPATH=src uv run --locked --no-dev python tests/smoke_image.py bancartero:test amd64
```

The check reads `docker image save` without unpacking files onto the host. After the pinned Python base's four layers, it checks each application layer against the checkout: work directory, notices, schema and tracked runtime Python files only. Extra files (including replay tools and tests), links and deletions fail even if hidden later. Review the layer boundary when changing the base or Dockerfile; this is not base-image verification.

With networking disabled, the check substitutes a fictional mailbox only at `watch.connect`. It tests the standalone workers and combined service, including SIGINT, SIGTERM, checkpoint recovery and a single durable file across restart. These disposable bind mounts use the local runner's UID/GID to preserve ownership checks; the offline commands use the image default. No Gmail access or credentials are needed.

Before any release, review [coverage limits](formats.md), source history, image layers and notices, and obtain explicit owner approval for the exact version tag and destination. Repository and package visibility require separate decisions. Only after approval should a reviewed publishing change target GHCR. Verify both platforms in the published manifest, digest, package visibility and a clean pull on each target before declaring a release.
