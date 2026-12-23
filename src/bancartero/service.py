"""One continuous watcher and one publisher, with independent SQLite connections."""

import signal
from pathlib import Path
from threading import Event, Thread, get_ident

from . import delivery, watch
from .config import Settings
from .store import Store
from .webhook import Webhook


def serve(settings: Settings, target: Path | Webhook, *, keep_payloads: bool = False) -> None:
    database = settings.database
    stop = Event()
    main = get_ident()
    failed = False
    starting = interrupted = False

    def cancel() -> None:
        nonlocal interrupted
        # Guard against a signal before taking the Event lock.
        interrupted = True
        stop.set()

    def interrupt(signum: int, frame: object) -> None:
        if not interrupted:
            cancel()
            if not starting:
                raise KeyboardInterrupt

    def publish() -> None:
        nonlocal failed
        try:
            delivery.drain(
                database,
                target,
                keep_payloads=keep_payloads,
                stop=stop,
                expected_source=settings.source,
            )
        except Exception:  # noqa: BLE001
            # Interrupt even an idle watcher; never log exception text from a worker.
            failed = True
            if not stop.is_set():
                signal.pthread_kill(main, signal.SIGINT)

    def start() -> None:
        nonlocal starting
        # A live thread may not have an ident to join until start() returns.
        starting = True
        try:
            worker.start()
        finally:
            starting = False
        if interrupted:
            raise KeyboardInterrupt

    previous = {sig: signal.getsignal(sig) for sig in (signal.SIGINT, signal.SIGTERM)}
    try:
        for sig in previous:
            signal.signal(sig, interrupt)
        settings.password()
        if isinstance(target, Path):
            delivery.check_directory(database, target)
        with delivery._publisher(database):
            # Drain an existing queue even during an IMAP outage, but never another mailbox's.
            existing = database.exists()
            if existing:
                with Store(database, existing=True) as store, store.db:
                    store.checkpoint(settings.source)
                    # Upgrade preview queues before both workers try to create the ledger.
                    store.prepare_delivery()
            worker = Thread(target=publish, name="publisher")
            try:
                if existing:
                    start()
                watch.run(
                    settings,
                    ready=None if existing else start,
                    cancelled=stop.is_set,
                    on_fatal=cancel,
                )
            finally:
                cancel()
                if worker.ident is not None:
                    worker.join()
    except KeyboardInterrupt:
        if not failed:
            raise
    finally:
        for sig, handler in previous.items():
            signal.signal(sig, handler)
    if failed:
        raise RuntimeError("publisher stopped") from None
