# Docker Compose

**English** · [Español](docker.es.md)

Use Linux, Docker Engine and Compose v2 or later. No host Python is needed for Bancartero. From the directory containing [compose.yaml](../compose.yaml):

```sh
docker pull ghcr.io/leonardomor/bancartero:0.2.1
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

- **JSON files:** Create persistent `out/` and run `docker compose up -d run`. Give consumers access only to `out/`. Rescan on startup and periodically even with file notifications. Example: [Hermes](../examples/hermes/inbox.md).
- **Signed webhooks:** Prepare `webhook.toml` and the `webhook` key file and run `docker compose up -d run-webhook`. See [signed POST](webhooks.md).

Check `docker compose ps -a`. The container runs `run --config /config.toml` with one destination. Its two threads watch Gmail and deliver queued events using separate SQLite connections. They retry independently. A fatal error stops the service. The example has no automatic restart policy.

Stop with `docker compose stop run` or `docker compose stop run-webhook`; SIGINT/SIGTERM exit 130 is expected. Allow time for the current delivery and IMAP logout. Increase the example’s `stop_grace_period` (75 seconds) for slow receivers or long webhook timeouts. The socket timeout is not a total request deadline. If Docker kills the process before it records the acknowledgment, the receiver may see the same event again.

Run only one watcher and one publisher per database. To count queued events without publishing, use the [CLI status command](cli.md).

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

Pulling the image does not install a host command. See the [CLI guide](cli.md)
for a per-user install or alias. For a system-wide install from a trusted
checkout, use `sudo install -m 0755 scripts/bancartero /usr/local/bin/bancartero`.
Run the wrapper as an authorized Docker user, not with `sudo`.

## Backup and recovery

Stop the combined service or, if using separate containers, stop both the watcher and the publisher. Pause consumers. Back up the entire `state/` directory (including SQLite sidecars), output and consumer state together. Preserve ownership and permissions, encrypt the backup and test restoration in separate private directories.

If state is incomplete, do not delete the database or reset the checkpoint. Restoring a checkpoint can replay notices. Reconcile deliveries and downstream actions before resuming.

## Release gate

CI builds the same checkout for Linux AMD64 and ARM64 (using QEMU on disposable runners). It checks architecture, runtime UID, Compose restrictions, bank registry, both event schemas, fixture output and licenses. Both platforms must pass. CI is read-only. Publication requires a signed tag and manual dispatch of `release.yml` from `master` for the approved commit. Only the publish job can write packages.

Run the same gate from the checkout against a local build (use `arm64` on ARM):

```sh
PYTHONPATH=src uv run --locked --no-dev python tests/smoke_image.py bancartero:test amd64
```

The check reads `docker image save` without unpacking files onto the host. After the pinned Python base's four layers, it checks each application layer against the checkout: work directory, notices, schema and tracked runtime Python files only. Extra files (including replay tools and tests), links and deletions fail even if hidden later. Review the layer boundary when changing the base or Dockerfile; this is not base-image verification.

With networking disabled, the check substitutes a fictional mailbox only at `watch.connect`. It tests the standalone workers and combined service, including SIGINT, SIGTERM, checkpoint recovery and a single durable file across restart. These disposable bind mounts use the local runner's UID/GID to preserve ownership checks; the offline commands use the image default. No Gmail access or credentials are needed.

Before any release, review [coverage limits](formats.md), source history, image layers and notices, and obtain explicit owner approval for the exact version tag and destination. Repository and package visibility require separate decisions. Only after approval should a reviewed publishing change target GHCR. Verify both platforms in the published manifest, digest, package visibility and a clean pull on each target before declaring a release.
