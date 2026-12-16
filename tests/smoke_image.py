"""Offline container acceptance checks. Run explicitly after building the image."""

import json
import subprocess
import sys
from pathlib import Path


def output(*args: str, data: bytes = b"") -> bytes:
    return subprocess.run(
        args, input=data, stdout=subprocess.PIPE, check=True, timeout=90
    ).stdout


def check(image: str, arch: str) -> None:
    config = json.loads(
        output("docker", "compose", "--profile", "*", "config", "--format", "json")
    )
    services = config["services"]
    assert set(services) == {"offline", "watch", "deliver"}
    assert not services["offline"].get("profiles")
    assert services["deliver"]["profiles"] == ["files"]
    for name, service in services.items():
        assert service["read_only"] and service["cap_drop"] == ["ALL"]
        assert service["security_opt"] == ["no-new-privileges:true"]
        assert not service.get("ports") and not service.get("privileged")
        assert service["pull_policy"] == "never"
        mounts = {v["target"]: v for v in service.get("volumes", [])}
        assert all(not v["bind"].get("create_host_path") for v in mounts.values())
        if name == "watch":
            assert service["profiles"] == ["mail"] and service["stop_signal"] == "SIGINT"
            assert set(mounts) == {"/config.toml", "/run/secrets/gmail", "/state"}
            assert (
                mounts["/config.toml"]["read_only"]
                and mounts["/run/secrets/gmail"]["read_only"]
            )
        else:
            assert service["network_mode"] == "none"
            assert set(mounts) == ({"/state", "/out"} if name == "deliver" else set())
    [metadata] = json.loads(output("docker", "image", "inspect", image))
    assert metadata["Architecture"] == arch and metadata["Os"] == "linux"
    assert metadata["Config"]["User"] == "65532:65532"
    run = [
        "docker",
        "run",
        "--rm",
        "-i",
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
        actual = output(*run, image, *args, data=data)
        assert actual and actual == expected
        if data:
            item = json.loads(actual)
            assert item["merchant"] == "Example Market" and item["amount"] == "12450.00"
            assert item["amount_raw"] == "12,450.00"
        if args == ("banks",):
            assert b"demo" not in actual.lower()
    for name in ("LICENSE", "THIRD_PARTY_NOTICES", "schema/event-v1.json"):
        assert output(*run, "--entrypoint", "cat", image, name) == Path(name).read_bytes()


if __name__ == "__main__":
    check(sys.argv[1], sys.argv[2])
