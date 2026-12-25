import json
import subprocess
import sys
from pathlib import Path

import pytest

from bancartero.parser import parse


@pytest.mark.parametrize("filename", ["README.md", "README.es.md"])
def test_readme_matches_offline_parser(filename: str) -> None:
    message = Path("tests/fixtures/bac/purchase.mime").read_bytes()
    readme = Path(filename).read_text()
    assert "![" in readme and "(docs/gmail.png)" in readme
    assert Path("docs/gmail.png").read_bytes().startswith(b"\x89PNG\r\n\x1a\n")
    assert [json.loads(readme.split("```json\n", 1)[1].split("```", 1)[0])] == parse(message)


def preview(module: str, **changes: str) -> subprocess.CompletedProcess[str]:
    event = json.loads(Path("examples/purchase.json").read_bytes())
    return subprocess.run(
        [sys.executable, "-B", "-m", f"examples.{module}"],
        env={"PYTHONPATH": "src"},
        input=json.dumps(event | changes),
        text=True,
        capture_output=True,
        check=False,
        timeout=10,
    )


def test_hermes_note() -> None:
    assert preview("hermes.notify").stdout.strip() == "Demo · Groceries · CRC 12450.00"
    assert preview("hermes.notify", merchant="Other").stdout.strip() == (
        "Demo · Needs review · CRC 12450.00"
    )


def test_ynab_preview() -> None:
    assert json.loads(preview("ynab.preview").stdout) == {
        "transaction": {
            "account_id": "00000000-0000-4000-8000-000000000001",
            "payee_name": "Example Market",
            "date": "2026-10-14",
            "amount": -12450000,
            "cleared": "uncleared",
            "approved": False,
        }
    }
    assert preview("ynab.preview", currency="USD").returncode != 0


@pytest.mark.parametrize("module", ["hermes.notify", "ynab.preview"])
def test_skip_unverified(module: str) -> None:
    result = preview(module, trust="unverified")
    assert (
        result.returncode != 0 and not result.stdout and "Example Market" not in result.stderr
    )
