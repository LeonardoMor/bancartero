# Docker Compose and rollback

This is a private source preview, not a published image. Use Linux with Docker Engine, Buildx and Compose v2 or later. No host Python installation is needed to run it. Build from a clean, reviewed checkout with no private data:

```sh
docker buildx build --check .
docker buildx build --load -t bancartero:test .
docker compose --profile '*' config --quiet
docker compose run --rm -T offline parse < tests/fixtures/bac/purchase.mime
```

Expect `Example Market`, `12450.00` CRC and `unverified`. The default service lists banks and exits. It has no network or mounts. There are no published ports. The image defaults to UID:GID `65532:65532`; Compose drops capabilities, disables privilege escalation, uses a read-only root and never pulls implicitly. Do not replace the local tag while a job is running.

## Optional services

Copy only `compose.yaml` into a dedicated private directory outside the checkout and run Compose there. Do not enable mail without separate authorization. An explicit service name activates its profile. Check that no unintended `COMPOSE_PROFILES` or override files are set.

- `watch` (profile `mail`): follow the [watcher setup](watch.md). Use `config.toml`, `gmail` and `state/` beside the Compose file, with the container paths in `config.example.toml`, including `/state/events.sqlite`. The two files are mounted read-only; missing sources are not created. The credential must belong to the mapped runtime UID with mode 0400 or 0600. Keep configuration readable only by that UID. Only this service needs network access. After approval, `docker compose up -d watch` starts one watcher. The first successful connection establishes the new-mail baseline. Stop with `docker compose stop watch`; SIGINT allows cleanup (exit 130 is expected for an interrupted watch). Investigate failures before restarting; there is no automatic restart on invalid state.
- `deliver` (profile `files`): prepare a separate `out/`. Both directories must be persistent, mode 0700 and owned by the mapped UID. Only `state/` and `out/` are mounted. Run `docker compose run --rm -T deliver deliver --database /state/events.sqlite --out /out --status` to inspect backlog. `docker compose run --rm -T deliver` publishes one batch, including older unpublished events. Schedule separately without overlap. See [delivery and retention](delivery.md). Never point a consumer at `state/`.

## Upgrade and recovery

Stop scheduling delivery, let the active batch finish, stop the watcher and pause consumers. Confirm no process is using the volumes. Record the exact image ID, configuration version and consumer checkpoint. Before a migration, back up the **entire** state directory including any SQLite sidecars, output and consumer state together. Preserve modes and owners, encrypt backups, and verify a restore into separate private directories. Keep the previous image available locally. Do not migrate the only copy.

To roll back, stop all writers again. Preserve the failed state separately. Use the earlier compatible image and configuration; restore a matched backup if the schema changed. For a future approved registry release, explicitly pull the previous verified `ghcr.io/leonardomor/bancartero@sha256:…` digest and set `BANCARTERO_IMAGE` to that full reference. For a local build, tag the saved image ID with a distinct local tag and set the variable to that tag. Run the offline fixture first. Reconcile missing mail, file deliveries and downstream effects before resuming; a restored checkpoint can replay notices. Never reset continuity to silence an error.

## Release gate

CI builds the same checkout separately for Linux AMD64 and ARM64 (emulated via QEMU on disposable runners). It checks the image architecture, runtime UID, Compose restrictions, bank registry, both schemas, fixture output and license files. A failed or skipped architecture blocks release. The reusable image workflow has read-only permissions, no registry login and a disabled publication job. Pushing a tag publishes nothing.

Run the same gate from the checkout against a local build (use `arm64` on ARM):

```sh
PYTHONPATH=src uv run --locked --no-dev python tests/smoke_image.py bancartero:test amd64
```

The check reads `docker image save` without unpacking files onto the host. After the pinned Python base's four layers, it checks each application layer against the checkout: work directory, notices, schema and tracked runtime Python files only. Extra files (including replay tools and tests), links and deletions fail even if hidden later. Review the layer boundary when changing the base or Dockerfile; this is not base-image verification.

With networking disabled, the check substitutes a fictional mailbox only at `watch.connect`. It interrupts the watcher with SIGINT (exit 130), restarts against the saved SQLite checkpoint and checks that the same single event is delivered once to a private file. These disposable bind mounts use the local runner's UID/GID to preserve ownership checks; the offline commands use the image default. No Gmail access or credentials are needed.

Before any release, review [coverage limits](formats.md), source history, image layers and notices, and obtain explicit owner approval for the exact version tag and destination. Repository and package visibility require separate decisions. Only after approval should a reviewed publishing change target GHCR. Verify both platforms in the published manifest, digest, package visibility and a clean pull on each target before declaring a release.
