# Docker Compose and rollback

Use Linux, Docker Engine and Compose v2 or later. No host Python is needed for Bancartero. From the directory containing [compose.yaml](../compose.yaml):

```sh
docker pull ghcr.io/leonardomor/bancartero:0.1.1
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

Expect `Example Market`, `12450.00` CRC and `unverified`. The default service lists banks and exits. No inbound ports. Compose drops capabilities, disables privilege escalation, uses a read-only root and never pulls implicitly. The image uses UID:GID `65532:65532`; use a Compose `user` override on both workers if your local file consumer needs another non-root UID. Do not replace an image tag while a job is running.

## Optional services

For continuous monitoring and delivery, run **two containers from the same image**: `watch` and exactly one of `deliver` or `webhook`. They share `state/events.sqlite`. The watcher records new events even when the destination is unavailable. The delivery worker retries pending events without needing access to Gmail.

Copy `compose.yaml` to a private directory outside the checkout. Prepare [config.toml](../config.example.toml), `gmail` and persistent `state/` beside it using the [configuration reference](configuration.md). Mounts fail if sources are missing. Run the commands below from that directory. Naming a service activates its profile; never start all profiles together.

After authorizing mailbox access, run this once **before starting the workers**. A new database starts at the current end of the mailbox, skipping existing mail. An existing database resumes from its saved position. Do not run this command alongside an active watcher.

```sh
docker compose run --rm -T watch watch --config /config.toml --once
```

Choose **one** command per database:

- **JSON files:** Create a persistent `out/` directory, then run `docker compose up -d watch deliver`.
- **Signed webhooks:** Prepare `webhook.toml` and the `webhook` secret file, then run `docker compose up -d watch webhook`.

Run `docker compose ps -a` to check that `watch` and the chosen delivery service are running. The `--once` container exits and is removed; it is not a third service.

- `watch` (profile `mail`) mounts only state and read-only Gmail configuration and credential. See [safety and recovery](watch.md).
- `deliver` (profile `files`) mounts only `state/` and `out/`, without networking. Give consumers access only to `out/`. A consumer should rescan on startup and periodically even with file notifications. Example: [Hermes](../examples/hermes/README.md).
- `webhook` (profile `webhook`) mounts only state and read-only webhook configuration and key. See [signed POST](webhooks.md). It needs outbound networking.

Both publishers use `--follow`. **Upgrade change:** `docker compose run --rm -T deliver` now follows; for a single batch use `docker compose run --rm -T deliver deliver --database /state/events.sqlite --out /out` (append `--status` for counts only). SQLite drops newly finalized payloads unless `--keep-payloads` is set. Review [the handoff contract](delivery.md) before switching. Stop with `docker compose stop watch deliver` (or `watch webhook`); SIGINT exit 130 is expected. Check `ps -a` and investigate failures before restarting. The base project does not automatically restart after a host reboot.

## Optional host command

Pulling the image does not install host files. To opt in on a Docker-enabled Linux host:

```sh
sudo install -m 0755 scripts/bancartero /usr/local/bin/bancartero
bancartero banks
bancartero schema --watch
bancartero parse < tests/fixtures/bac/purchase.mime
```

Offline commands use Docker directly with no mounts or network. `watch` and `deliver` forward container arguments via Compose. `status` counts pending file deliveries. For those commands set `BANCARTERO_COMPOSE` to the absolute path of a trusted Compose file or run from that project directory. The wrapper does not elevate privileges. Run only as an authorized Docker user. Do not run a second watcher alongside a service.

## Upgrade and recovery

Stop scheduling delivery, let the active batch finish, stop the watcher and pause consumers. Confirm no process is using the volumes. Record the exact image ID, configuration version and consumer checkpoint. Before a migration, back up the **entire** state directory including any SQLite sidecars, output and consumer state together. Preserve modes and owners, encrypt backups, and verify a restore into separate private directories. Keep the previous image available locally. Do not migrate the only copy.

To roll back, stop all writers again. Preserve the failed state separately. Use the earlier compatible image and configuration; restore a matched backup if the schema changed. For a registry release, explicitly pull the previous verified `ghcr.io/leonardomor/bancartero@sha256:…` digest and set `BANCARTERO_IMAGE` to that full reference. For a local build, tag the saved image ID with a distinct local tag and set the variable to that tag. Run the offline fixture first. Reconcile missing mail, file deliveries and downstream effects before resuming; a restored checkpoint can replay notices. Never reset continuity to silence an error.

## Release gate

CI builds the same checkout separately for Linux AMD64 and ARM64 (emulated via QEMU on disposable runners). It checks the image architecture, runtime UID, Compose restrictions, bank registry, both schemas, fixture output and license files. A failed or skipped architecture blocks release. CI is read-only. A tag alone publishes nothing. For this release only, after green master CI and approval, sign the annotated tag `v0.1.1` at that commit using a registered owner SSH signing key and manually dispatch `release.yml` from master with `revision` equal to the full SHA. The publish job alone receives package write access. Check both clean pull jobs and verify anonymous access separately; package visibility is independent of source visibility.

Run the same gate from the checkout against a local build (use `arm64` on ARM):

```sh
PYTHONPATH=src uv run --locked --no-dev python tests/smoke_image.py bancartero:test amd64
```

The check reads `docker image save` without unpacking files onto the host. After the pinned Python base's four layers, it checks each application layer against the checkout: work directory, notices, schema and tracked runtime Python files only. Extra files (including replay tools and tests), links and deletions fail even if hidden later. Review the layer boundary when changing the base or Dockerfile; this is not base-image verification.

With networking disabled, the check substitutes a fictional mailbox only at `watch.connect`. It interrupts the watcher with SIGINT (exit 130), restarts against the saved SQLite checkpoint and checks that the same single event is delivered once to a private file. These disposable bind mounts use the local runner's UID/GID to preserve ownership checks; the offline commands use the image default. No Gmail access or credentials are needed.

Before any release, review [coverage limits](formats.md), source history, image layers and notices, and obtain explicit owner approval for the exact version tag and destination. Repository and package visibility require separate decisions. Only after approval should a reviewed publishing change target GHCR. Verify both platforms in the published manifest, digest, package visibility and a clean pull on each target before declaring a release.
