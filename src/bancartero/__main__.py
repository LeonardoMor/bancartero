"""Bancartero command line. Only watch may contact a provider."""

import argparse
import json
import re
import sys
from pathlib import Path

from .banks import discover
from .mail import MAX_BYTES
from .parser import parse
from .schema import schema

__all__ = ["main", "parse"]


def main() -> int:
    parser = argparse.ArgumentParser(prog="bancartero")
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("parse")
    commands.add_parser("banks")
    commands.add_parser("schema").add_argument("--watch", action="store_true")
    delivery = commands.add_parser(
        "deliver",
        allow_abbrev=False,
        description="Publish up to 100 local events atomically, one file at a time.",
    )
    delivery.add_argument("--database", type=Path, required=True)
    delivery.add_argument("--out", type=Path, required=True)
    delivery.add_argument("--status", action="store_true", help="count unpublished events only")
    watcher = commands.add_parser(
        "watch",
        allow_abbrev=False,
        description="Read-only Gmail preview; first start skips existing messages.",
    )
    watcher.add_argument("--config", type=Path, required=True)
    mode = watcher.add_mutually_exclusive_group()
    mode.add_argument("--once", action="store_true", help="checkpoint a single scan and exit")
    mode.add_argument(
        "--dry-run", action="store_true", help="counts only, no database; requires --uids"
    )
    watcher.add_argument("--uids", metavar="FIRST:LAST", help="dry run only, at most 500 UIDs")
    args = parser.parse_args()
    command = args.command
    if command == "deliver":
        from .delivery import deliver

        try:
            counts = deliver(args.database, args.out, status=args.status)
        except KeyboardInterrupt:
            return 130
        except Exception:  # noqa: BLE001
            # Filesystem and SQLite errors may include private input.
            print(
                "bancartero: delivery stopped; check state and output volume", file=sys.stderr
            )
            return 1
        print(json.dumps(counts))
        return 0
    if command == "watch":
        from .config import load
        from .store import ContinuityError
        from .watch import run

        history = None
        if args.dry_run or args.uids is not None:
            if not args.dry_run or not re.fullmatch(
                r"[1-9][0-9]{0,9}:[1-9][0-9]{0,9}", args.uids or ""
            ):
                watcher.error("use --dry-run with --uids FIRST:LAST")
            first, last = map(int, args.uids.split(":"))
            if not first <= last <= 4294967295 or last - first >= 500:
                watcher.error("invalid UID range")
            history = (first, last)
        try:
            run(load(args.config), once=args.once, history=history)
        except KeyboardInterrupt:
            return 130
        except ContinuityError:
            print(
                "bancartero: mailbox continuity lost; review checkpoint before restarting",
                file=sys.stderr,
            )
            return 1
        except Exception:  # noqa: BLE001
            # IMAP, config and parser exceptions can contain private input.
            print(
                "bancartero: watcher stopped; check settings, access and state", file=sys.stderr
            )
            return 1
        return 0
    if command == "schema":
        print(json.dumps(schema(watch=args.watch), indent=2))
        return 0
    if command == "banks":
        for bank in discover():
            print(bank.name, ", ".join(template.id for template in bank.templates), sep=": ")
        return 0
    try:
        records = parse(sys.stdin.buffer.read(MAX_BYTES + 1))
    except ValueError:
        print("bancartero: invalid or unsupported message", file=sys.stderr)
        return 1
    for record in records:
        print(json.dumps(record, sort_keys=True, allow_nan=False))
    return 0


if __name__ == "__main__":
    sys.exit(main())
