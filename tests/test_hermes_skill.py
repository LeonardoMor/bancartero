import json
import subprocess
import sys
from pathlib import Path

from bancartero.parser import parse
from bancartero.schema import schema


def test_hermes_dry_run(tmp_path: Path) -> None:
    out = tmp_path / "out"
    out.mkdir(mode=0o700)
    contract = tmp_path / "watch.json"
    contract.write_text(json.dumps(schema(watch=True)))
    [event] = parse(Path("tests/fixtures/bac/purchase.mime").read_bytes())
    event["trust"] = "verified"  # Simulate the watcher on fictional mail.
    file = out / f"{event['event_id']}.json"
    body = json.dumps(event) + "\n"
    file.write_text(body)
    file.chmod(0o600)
    (out / ".bancartero-staging").touch()

    def run() -> subprocess.CompletedProcess[str]:
        cmd = (sys.executable, "-I", "-B", "examples/hermes/dry_run.py", out, contract)
        return subprocess.run(cmd, check=False, capture_output=True, text=True, timeout=10)

    result = run()
    assert result.returncode == 0 and not result.stderr
    assert json.loads(result.stdout) == {"parsed": 1, "needs_review": 0, "ignored": 0}
    assert file.read_text() == body

    for bad in (dict(event, event_id="0" * 64), dict(event, trust="unverified")):
        file.write_text(json.dumps(bad) + "\n")
        result = run()
        assert result.returncode == 1 and not result.stdout
        assert result.stderr == "Inbox validation failed\n"

    file.write_text(body)
    file.rename(tmp_path / "outside")
    file.symlink_to(tmp_path / "outside")
    assert run().returncode == 1
