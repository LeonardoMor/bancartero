import json
import os
import subprocess
import sys
from pathlib import Path

import pytest
from jsonschema import Draft202012Validator


def invoke(*args: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [sys.executable, "-B", "-m", "bancartero", *args],
        env={**os.environ, "PYTHONPATH": "src"},
        text=True,
        capture_output=True,
        timeout=8,
        check=False,
    )


def test_run_requires_one_destination_and_the_watcher_database(tmp_path: Path) -> None:
    help_text = invoke("run", "--help")
    assert help_text.returncode == 0 and "--keep-payloads" in help_text.stdout
    for options in ((), ("--out", "x", "--webhook", "y"), ("--out", "x", "--database", "y")):
        assert invoke("run", "--config", "missing", *options).returncode == 2
    failed = invoke(
        "run",
        "--config",
        str(tmp_path / "private.toml"),
        "--webhook",
        str(tmp_path / "webhook.toml"),
    )
    assert failed.returncode == 1 and not failed.stdout and "private" not in failed.stderr


def test_command_guide() -> None:
    result = invoke("--help")
    assert result.returncode == 0 and not result.stderr
    for command in ("parse", "banks", "schema", "watch", "deliver", "run"):
        assert any(
            line.strip().startswith(command + " ") for line in result.stdout.splitlines()
        )
    assert "bancartero parse <" in result.stdout
    assert "unverified" in invoke("parse", "-h").stdout
    assert "watcher" in invoke("schema", "--help").stdout
    assert "signed" in invoke("run", "--help").stdout


def test_help() -> None:
    result = invoke("watch", "--help")
    assert result.returncode == 0 and "--uids" in result.stdout


@pytest.mark.parametrize(
    "options",
    [
        ("--dry-run",),
        ("--uids", "1:3"),
        ("--dry-run", "--uids", "0:3"),
        ("--dry-run", "--uids", "1:501"),
        ("--dry-run", "--uids", "1:2", "--once"),
        ("--dry-run", "--uids", "2:1"),
        ("--dry-run", "--uids", "1:*"),
    ],
)
def test_require_bounded_history(options: tuple[str, ...]) -> None:
    result = invoke("watch", "--config", "missing.toml", *options)
    assert result.returncode == 2 and not result.stdout


def test_failure_is_sanitized(tmp_path: Path) -> None:
    path = tmp_path / "settings.toml"
    path.write_text('username="private@example.invalid"\npassword="fake-only"')
    result = invoke("watch", "--once", "--config", str(path))
    assert result.returncode == 1 and not result.stdout
    assert all(s not in result.stderr for s in ("private", "fake-only", "Traceback", str(path)))


def test_watch_contract() -> None:
    result = invoke("schema", "--watch")
    assert result.returncode == 0
    validator = Draft202012Validator(json.loads(result.stdout))
    item = json.loads(
        subprocess.check_output(
            [sys.executable, "-m", "bancartero", "parse"],
            env={**os.environ, "PYTHONPATH": "src"},
            input=Path("tests/fixtures/bac/purchase.mime").read_bytes(),
        )
    )
    assert not validator.is_valid(item)
    validator.validate({**item, "trust": "verified"})
    hold = {
        "bank": "Unknown",
        "template": "mail.review.v1",
        "event_id": "0" * 64,
        "schema_version": 1,
        "status": "needs_review",
        "trust": "unverified",
        "reason": "header_too_large",
    }
    validator.validate(hold)
    assert not validator.is_valid({**hold, "amount": "1.00"})
    assert not validator.is_valid({**hold, "trust": "verified"})
