"""Count watcher events without acknowledging files or logging their contents."""

import json
import os
import re
import stat
import sys
from pathlib import Path

from jsonschema import Draft202012Validator


def scan(out: Path, schema: Path) -> dict[str, int]:
    directory = out.lstat()
    if directory.st_uid != os.getuid() or directory.st_mode != stat.S_IFDIR | 0o700:
        raise ValueError
    contract = json.loads(schema.read_text(encoding="utf-8"))
    Draft202012Validator.check_schema(contract)
    validator = Draft202012Validator(contract)
    counts = {"parsed": 0, "needs_review": 0, "ignored": 0}
    for path in out.iterdir():
        if not re.fullmatch(r"[0-9a-f]{64}\.json", path.name):
            continue
        fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
        with os.fdopen(fd, encoding="utf-8") as stream:
            info = os.fstat(fd)
            if info.st_uid != os.getuid() or info.st_mode != stat.S_IFREG | 0o600:
                raise ValueError
            event = json.load(stream)
        validator.validate(event)
        if event["event_id"] != path.stem:
            raise ValueError
        counts[event["status"]] += 1
    return counts


if __name__ == "__main__":
    if len(sys.argv) != 3:
        sys.exit("usage: dry_run.py OUT WATCH_SCHEMA")
    try:
        print(json.dumps(scan(Path(sys.argv[1]), Path(sys.argv[2]))))
    except Exception:  # noqa: BLE001 - Never send exception payloads to cron logs.
        sys.exit("Inbox validation failed")
