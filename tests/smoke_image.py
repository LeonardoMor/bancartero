"""Offline container acceptance checks. Run explicitly after building the image."""

import json
import os
import sqlite3
import subprocess
import sys
import tarfile
import time
from contextlib import closing
from pathlib import Path
from tempfile import TemporaryDirectory, TemporaryFile
from uuid import uuid4


def output(*args: str, data: bytes = b"") -> bytes:
    name = None
    if args[:2] == ("docker", "run") and "--rm" in args:
        name = "bancartero-smoke-" + uuid4().hex
        args = (*args[:2], "--name", name, *args[2:])
    try:
        return subprocess.run(
            args, input=data, stdout=subprocess.PIPE, check=True, timeout=90
        ).stdout
    except subprocess.TimeoutExpired, KeyboardInterrupt:
        # Killing the attached client does not stop the container.
        if name:
            subprocess.run(["docker", "rm", "-fv", name], timeout=30, check=False)
        raise


def layers(archive: tarfile.TarFile) -> None:
    manifest = archive.extractfile("manifest.json")
    assert manifest is not None
    [candidate] = json.load(manifest)
    # Pinned python:3.14-slim has four layers; then WORKDIR and three COPYs.
    names = candidate["Layers"]
    assert len(names) == 8, "review base and Dockerfile layers"
    sources = output("git", "ls-files", "--", "src/bancartero/*.py").decode().splitlines()
    assert sources and not any("replay" in p or "test" in p for p in sources)
    groups = [[], ["LICENSE", "THIRD_PARTY_NOTICES"], ["schema/event-v1.json"], sources]
    for name, paths in zip(names[4:], groups, strict=True):
        files = {"app/" + p.removeprefix("src/"): Path(p) for p in paths}
        dirs = {"app"} | {str(d) for p in files for d in Path(p).parents if d != Path(".")}
        blob = archive.extractfile(name)
        assert blob is not None
        with tarfile.open(fileobj=blob, mode="r|*") as layer:
            for item in layer:
                if item.isdir():
                    assert item.name in dirs, item.name
                    continue
                assert item.isfile() and item.name in files, item.name
                data = layer.extractfile(item)
                assert data is not None and data.read() == files.pop(item.name).read_bytes(), (
                    item.name
                )
        assert not files, files


def retained(state: Path) -> dict[str, object]:
    with closing(
        sqlite3.connect(f"{(state / 'events.sqlite').as_uri()}?mode=ro", uri=True)
    ) as db:
        assert db.execute("SELECT validity, uid FROM checkpoint").fetchall() == [(99, 7)]
        [(key, payload)] = db.execute("SELECT event_id, payload FROM events")
        event: dict[str, object] = json.loads(payload)
        assert event["event_id"] == key and event["trust"] == "verified"
        assert event["amount"] == "12450.00"
        return event


def lifecycle(run: list[str], image: str) -> None:
    with TemporaryDirectory() as tmp:
        state, out = Path(tmp) / "state", Path(tmp) / "out"
        state.mkdir(0o700)
        out.mkdir(0o700)
        (state / "purchase.mime").write_bytes(
            Path("tests/fixtures/bac/purchase.mime").read_bytes()
        )
        (state / "dummy").touch(0o600)
        (state / "dummy").write_text("fictional")
        (state / "config.toml").write_text(
            'username="reader@example.invalid"\npassword_file="/state/dummy"\n'
            'database="/state/events.sqlite"\n'
        )
        bound = [
            *run,
            "--user",
            f"{os.getuid()}:{os.getgid()}",
            "--mount",
            f"type=bind,src={state},dst=/state",
        ]
        watch = [
            "--entrypoint",
            "python",
            image,
            "-B",
            "-c",
            Path("tests/image_lifecycle.py").read_text(),
            "watch",
            "--config",
            "/state/config.toml",
        ]
        name = "bancartero-smoke-" + uuid4().hex
        try:
            output(*bound, "-d", "--name", name, *watch)
            deadline = time.monotonic() + 60
            while not (state / "ready").exists():
                if time.monotonic() >= deadline:
                    raise TimeoutError("watcher did not commit")
                time.sleep(0.1)
            output("docker", "stop", "--signal", "SIGINT", "--timeout", "30", name)
            assert output("docker", "wait", name).strip() == b"130"
            assert json.loads(output("docker", "logs", name)) == {"parsed": 1}
        finally:
            output("docker", "rm", "-fv", name)
        event = retained(state)
        assert json.loads(output(*bound, "--rm", *watch, "--once")) == {}
        assert retained(state) == event
        deliver = [
            *bound,
            "--rm",
            "--mount",
            f"type=bind,src={out},dst=/out",
            image,
            "deliver",
            "--database",
            "/state/events.sqlite",
            "--out",
            "/out",
        ]
        assert json.loads(output(*deliver, "--status")) == {"pending": 1}
        for count in (1, 0):
            assert json.loads(output(*deliver)) == {"published": count, "pending": 0}
            [published] = out.iterdir()
            assert published.name == f"{event['event_id']}.json"
            assert published.lstat().st_mode == 0o100600
            assert json.loads(published.read_bytes()) == event
            with closing(sqlite3.connect(state / "events.sqlite")) as db:
                assert not db.execute("SELECT 1 FROM events").fetchone()
                assert db.execute("SELECT event_id FROM published").fetchall() == [
                    (published.stem,)
                ]

        # Start with no checkpoint, then resume the same mailbox without re-delivering.
        fresh = Path(tmp) / "combined"
        fresh.mkdir(0o700)
        for f in ("dummy", "config.toml", "purchase.mime"):
            (fresh / f).touch(0o600)
            (fresh / f).write_bytes((state / f).read_bytes())
        published.unlink()
        for sig in ("SIGINT", "SIGTERM"):
            ready = fresh / "ready"
            ready.unlink(missing_ok=True)
            try:
                output(
                    *bound[:-1],
                    f"type=bind,src={fresh},dst=/state",
                    "--mount",
                    f"type=bind,src={out},dst=/out",
                    "-d",
                    "--name",
                    name,
                    *watch[:-3],
                    "run",
                    *watch[-2:],
                    "--out",
                    "/out",
                )
                deadline = time.monotonic() + 60
                while not ready.exists() or (sig == "SIGINT" and not published.exists()):
                    if time.monotonic() >= deadline:
                        raise TimeoutError("combined run did not reach delivery")
                    time.sleep(0.1)
                output("docker", "stop", "--signal", sig, "--timeout", "30", name)
                assert output("docker", "wait", name).strip() == b"130"
            finally:
                output("docker", "rm", "-fv", name)
            if sig == "SIGINT":
                assert json.loads(published.read_bytes()) == event
                assert published.lstat().st_mode == 0o100600
                published.unlink()
            assert not list(out.iterdir())
            with closing(sqlite3.connect(fresh / "events.sqlite")) as db:
                assert db.execute("SELECT validity, uid FROM checkpoint").fetchall() == [
                    (99, 7)
                ]
                assert not db.execute("SELECT 1 FROM events").fetchone()
                assert db.execute("SELECT event_id FROM published").fetchall() == [
                    (published.stem,)
                ]


def check(image: str, arch: str) -> None:
    config = json.loads(
        output("docker", "compose", "--profile", "*", "config", "--format", "json")
    )
    services = config["services"]
    assert set(services) == {"offline", "watch", "deliver", "webhook", "run", "run-webhook"}
    assert not services["offline"].get("profiles")
    assert services["deliver"]["profiles"] == ["files"]
    for name, service in services.items():
        assert service["read_only"] and service["cap_drop"] == ["ALL"]
        assert service["security_opt"] == ["no-new-privileges:true"]
        assert not service.get("ports") and not service.get("privileged")
        assert service["pull_policy"] == "never"
        mounts = {v["target"]: v for v in service.get("volumes", [])}
        assert all(not v["bind"].get("create_host_path") for v in mounts.values())
        if name in {"run", "run-webhook"}:
            hook = name == "run-webhook"
            dest = ["--webhook", "/webhook.toml"] if hook else ["--out", "/out"]
            assert service["command"] == ["run", "--config", "/config.toml", *dest]
            assert service["profiles"] == [name] and service["stop_signal"] == "SIGINT"
            inputs = {"/config.toml", "/run/secrets/gmail"}
            if hook:
                inputs.update({"/webhook.toml", "/run/secrets/webhook"})
            assert set(mounts) == inputs | ({"/state"} if hook else {"/state", "/out"})
            assert all(bool(m.get("read_only")) == (p in inputs) for p, m in mounts.items())
        elif name == "watch":
            assert service["profiles"] == ["mail"] and service["stop_signal"] == "SIGINT"
            assert set(mounts) == {"/config.toml", "/run/secrets/gmail", "/state"}
            assert (
                mounts["/config.toml"]["read_only"]
                and mounts["/run/secrets/gmail"]["read_only"]
            )
        elif name == "webhook":
            assert service["profiles"] == ["webhook"]
            assert set(mounts) == {"/webhook.toml", "/run/secrets/webhook", "/state"}
            assert all(
                mounts[p]["read_only"] for p in ("/webhook.toml", "/run/secrets/webhook")
            )
        else:
            assert service["network_mode"] == "none"
            assert set(mounts) == ({"/state", "/out"} if name == "deliver" else set())
        if name in {"deliver", "webhook"}:
            assert "--follow" in service["command"] and service["stop_signal"] == "SIGINT"
    [metadata] = json.loads(output("docker", "image", "inspect", image))
    assert metadata["Architecture"] == arch and metadata["Os"] == "linux"
    assert metadata["Config"]["User"] == "65532:65532"
    image = metadata["Id"]
    with TemporaryFile() as saved:
        subprocess.run(
            ["docker", "image", "save", image], stdout=saved, timeout=120, check=True
        )
        saved.seek(0)
        with tarfile.open(fileobj=saved) as archive:
            layers(archive)
    run = [
        "docker",
        "run",
        "--pull=never",
        "--platform",
        "linux/" + arch,
        "--network",
        "none",
        "--read-only",
        "--cap-drop",
        "ALL",
        "--security-opt",
        "no-new-privileges",
    ]
    for args in (("banks",), ("schema",), ("schema", "--watch"), ("parse",)):
        data = (
            Path("tests/fixtures/bac/purchase.mime").read_bytes() if args == ("parse",) else b""
        )
        expected = output(sys.executable, "-B", "-m", "bancartero", *args, data=data)
        actual = output(*run, "--rm", "-i", image, *args, data=data)
        assert actual and actual == expected
        if data:
            item = json.loads(actual)
            assert item["merchant"] == "Example Market" and item["amount"] == "12450.00"
            assert item["amount_raw"] == "12,450.00"
        if args == ("banks",):
            assert b"demo" not in actual.lower()
    for name in ("LICENSE", "THIRD_PARTY_NOTICES", "schema/event-v1.json"):
        assert (
            output(*run, "--rm", "--entrypoint", "cat", image, name) == Path(name).read_bytes()
        )
    lifecycle(run, image)


if __name__ == "__main__":
    if not __debug__:
        raise SystemExit("Image checks require assertions; run without -O.")
    check(sys.argv[1], sys.argv[2])
