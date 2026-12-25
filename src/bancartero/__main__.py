"""Bancartero command line. Only watch, run and webhook delivery use the network."""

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
    parser = argparse.ArgumentParser(
        prog="bancartero",
        description="Turn Costa Rican bank emails into JSON transaction events.",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog=(
            "Examples:\n"
            "  bancartero parse < notice.eml\n"
            "  bancartero schema --watch\n"
            "  bancartero parse --help"
        ),
    )
    commands = parser.add_subparsers(
        title="commands", dest="command", required=True, metavar="COMMAND"
    )
    commands.add_parser(
        "parse",
        help="Read one email from stdin and print JSON lines offline.",
        description="Read one raw email (up to 1 MiB) from stdin. Print one JSON line per event. "
        "Offline events are unverified; unrelated mail produces no output.",
    )
    commands.add_parser(
        "banks",
        help="List supported banks and templates.",
        description="Print each bank and its template IDs, one bank per line.",
    )
    commands.add_parser(
        "schema",
        help="Print the JSON Schema for offline or watcher events.",
        description="Print the JSON Schema for offline parse output by default.",
    ).add_argument("--watch", action="store_true", help="show the watcher event schema instead")
    combined = commands.add_parser(
        "run",
        allow_abbrev=False,
        help="Watch Gmail and deliver events continuously.",
        description="Watch Gmail and deliver to one destination. First start skips existing mail.",
    )
    watcher = commands.add_parser(
        "watch",
        allow_abbrev=False,
        help="Queue Gmail events in SQLite without delivering them.",
        description="Read Gmail without modifying it. First start skips existing mail.",
    )
    for reader in (combined, watcher):
        reader.add_argument("--config", type=Path, required=True, help="watcher TOML file")
    delivery = commands.add_parser(
        "deliver",
        allow_abbrev=False,
        help="Publish queued events or count pending deliveries.",
        description="Publish up to 100 events from an initialized queue and exit by default.",
    )
    delivery.add_argument(
        "--database", type=Path, required=True, help="watcher's SQLite database"
    )
    for worker in (combined, delivery):
        destination = worker.add_mutually_exclusive_group(required=True)
        destination.add_argument(
            "--out", type=Path, metavar="DIR", help="write JSON files here"
        )
        destination.add_argument(
            "--webhook", type=Path, metavar="CONFIG", help="TOML file for signed HTTP POSTs"
        )
        worker.add_argument(
            "--keep-payloads", action="store_true", help="retain acknowledged JSON in SQLite"
        )
    action = delivery.add_mutually_exclusive_group()
    action.add_argument("--follow", action="store_true", help="drain continuously with backoff")
    action.add_argument(
        "--status", action="store_true", help="count pending events without sending"
    )
    mode = watcher.add_mutually_exclusive_group()
    mode.add_argument("--once", action="store_true", help="checkpoint a single scan and exit")
    mode.add_argument(
        "--dry-run", action="store_true", help="counts only, no database; requires --uids"
    )
    watcher.add_argument("--uids", metavar="FIRST:LAST", help="dry run only, at most 500 UIDs")
    args = parser.parse_args()
    command = args.command
    if command in ("deliver", "run"):
        from .config import load
        from .delivery import deliver, follow
        from .store import ContinuityError

        try:
            settings = load(args.config) if command == "run" else None
            database = settings.database if settings else args.database
            target = args.out
            if args.webhook:
                from .webhook import Webhook

                target = Webhook.load(args.webhook, database)
            if settings:
                from .service import serve

                serve(settings, target, keep_payloads=args.keep_payloads)
                return 0
            if args.follow:
                follow(database, target, keep_payloads=args.keep_payloads)
                return 0
            counts = deliver(
                database, target, status=args.status, keep_payloads=args.keep_payloads
            )
        except KeyboardInterrupt:
            return 130
        except ContinuityError:
            print("bancartero: review mailbox checkpoint before restarting", file=sys.stderr)
            return 1
        except Exception:  # noqa: BLE001
            # Filesystem and SQLite errors may include private input.
            if command == "run":
                print(
                    "bancartero: service stopped; check mail, state and destination",
                    file=sys.stderr,
                )
            else:
                print(
                    "bancartero: delivery stopped; check state and destination", file=sys.stderr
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
