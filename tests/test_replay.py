"""Only fictional mail ever runs under pytest."""

import json
import subprocess
import sys
from unittest.mock import MagicMock

import pytest
from replay import Notice, capture, example, replay


def test_batch_and_restart(capsys: pytest.CaptureFixture[str]) -> None:
    one = example()
    assert one.body is not None
    bad = Notice(one.header, one.body.replace(b"12,450.00", b"invalid"), 2)
    other = Notice(one.header, one.body, 3)
    result = replay([one, one, bad, other], burst=4, disconnect=3)
    assert result["messages"] == 4
    assert result["events"] == result["unique_messages"] == 3
    assert result["statuses"] == {"parsed": 2, "needs_review": 1}
    assert result["notifications"] == 1
    assert result["reconnections"] == 1
    assert result["restarted"] is True
    out = capsys.readouterr()
    for marker in ("Example Market", "12450.00", "Received:", "reader@"):
        assert marker not in out.out + out.err + json.dumps(result)


def test_timed_and_untrusted() -> None:
    one = example()
    assert one.body is not None
    other = Notice(one.header.replace(b"dkim=pass", b"dkim=fail"), None, 2, len(one.body))
    result = replay([other, one], interval=0.01)
    assert result["notifications"] == 2
    assert result["statuses"] == {"parsed": 1, "needs_review": 1}
    assert result["bodies"] == 1
    assert result["reasons"] == {"unverified_sender": 1}


def test_private_capture() -> None:
    one = example()
    assert one.body is not None
    sender = "notificacionbac@baccredomatic.cr"
    session = MagicMock()
    session._client.uid.side_effect = [
        ("OK", [b"5 7 8"]),
        ("OK", [b"1 (UID 7 FLAGS (\\Seen tag))", b"2 (FLAGS () UID 8)"]),
        ("OK", [b"1 (UID 7 FLAGS (TAG \\seen))", b"2 (FLAGS () UID 8)"]),
    ]
    session.headers.side_effect = [
        (one.header, len(one.body), 100),
        (one.header.replace(b"dkim=pass", b"dkim=fail"), len(one.body), 101),
    ]
    session.body.return_value = one.body
    items = capture(session, [sender], 2)
    assert len(items) == 2 and items[1].body is None
    session.body.assert_called_once_with(7, len(one.body))
    assert "Received:" not in repr(items)
    session._client.uid.reset_mock()
    with pytest.raises(ValueError):
        capture(session, ["other@example.invalid"], 1)
    session._client.uid.assert_not_called()


@pytest.mark.parametrize(
    "address", ["xnotificacionbac@baccredomatic.cr", "notificacion@baccredomatic.cr"]
)
def test_nonexact_newest_hit_aborts(address: str) -> None:
    sender = "notificacionbac@baccredomatic.cr"
    other = "notificacion@baccredomatic.cr"
    session = MagicMock()

    flags = ("OK", [b"1 (UID 5 FLAGS ())"])
    session._client.uid.side_effect = [("OK", [b"4 5"]), ("OK", [b""]), flags, flags]
    session.headers.return_value = (f"From: {address}\r\n\r\n".encode(), 80, 5)
    with pytest.raises(ValueError, match="sender"):
        capture(session, [sender, other], 1)
    session.headers.assert_called_once_with(5)
    session.body.assert_not_called()


def test_changed_flags_abort() -> None:
    session = MagicMock()
    session._client.uid.side_effect = [
        ("OK", [b"5"]),
        ("OK", [b"1 (UID 5 FLAGS ())"]),
        ("OK", [b"1 (UID 5 FLAGS (\\Seen))"]),
    ]
    session.headers.return_value = (example().header.replace(b"dkim=pass", b"dkim=fail"), 80, 5)
    with pytest.raises(ValueError, match="flags"):
        capture(session, ["notificacionbac@baccredomatic.cr"], 1)
    session.body.assert_not_called()


@pytest.mark.parametrize(
    "args",
    [
        ["--disconnect", "0"],
        ["--disconnect", "6"],
        ["--duplicate", "--disconnect", "7"],
        ["--per-sender", "100", "--duplicate"],
        ["--count", "500", "--duplicate"],
    ],
)
def test_preflight(args: list[str], monkeypatch: pytest.MonkeyPatch) -> None:
    from replay import main

    from bancartero.banks import routes

    access = MagicMock(side_effect=ValueError)
    monkeypatch.setattr("replay.load", access)
    monkeypatch.setattr("replay.example", access)
    if "--count" not in args:
        senders = sorted(routes()[0])[: 5 if "--per-sender" in args else 1]
        args = ["--gmail-config", "unused", *args]
        for sender in senders:
            args.extend(["--sender", sender])
    assert main(args) == 1
    access.assert_not_called()


def test_optimized_smoke_refused() -> None:
    result = subprocess.run(
        [sys.executable, "-B", "-O", "tests/smoke_image.py"], capture_output=True, check=False
    )
    assert result.returncode != 0 and b"assertions" in result.stderr


def test_cli_defaults(capsys: pytest.CaptureFixture[str]) -> None:
    from replay import main

    assert main(["--count", "5", "--duplicate"]) == 0
    result = json.loads(capsys.readouterr().out)
    assert result["messages"] == 6 and result["events"] == 5 and result["notifications"] == 1
    assert main(["--count", "501"]) != 0


def test_no_silent_loss() -> None:
    with pytest.raises(ValueError, match="missing event"):
        replay([Notice(b"From: other@example.invalid\r\n\r\n", None, 7, 80)])


def test_cli_sanitizes_failures(
    capsys: pytest.CaptureFixture[str], monkeypatch: pytest.MonkeyPatch
) -> None:
    from replay import main

    def fail(path: object) -> None:
        raise ValueError("untrusted private text")

    monkeypatch.setattr("replay.load", fail)
    assert (
        main(["--gmail-config", "unused", "--sender", "notificacionbac@baccredomatic.cr"]) == 1
    )
    output = capsys.readouterr()
    assert not output.out and "untrusted" not in output.err
