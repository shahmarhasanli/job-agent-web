"""The slow work beside the site: checks the job boards every hour, scores jobs and prepares applications.

uv run python -m app.worker     more than one may run at a time
"""

import logging
import threading

from app import main  # noqa: F401  (loads every feature, so the queue knows its handlers)
from app.core import alerts, db, files, queue, watch, worker_life
from app.features.account import retention
from app.features.jobs import service as jobs
from app.features.matching import ranking

log = logging.getLogger(__name__)
HELPERS = 4  # tasks done at once
URGENT_HELPERS = 2  # these do only urgent ones, so they never wait behind the others


def _repeat(work, wait: float, stop: threading.Event) -> None:
    """Run `work` again and again, resting when it found nothing to do. Trouble never ends it."""
    while not stop.is_set():
        try:
            busy = work()
        except Exception as e:
            alerts.failed(f"The worker's {work.__name__}", e)
            busy = False
        if not busy:
            stop.wait(wait)


def _fetch() -> bool:
    if checked := jobs.fetch_due():
        ranking.reload()
        log.info("Checked %s job boards", checked)
    return False


def _run_urgent() -> bool:
    return queue.run_next(urgent=True)


def start(stop: threading.Event) -> list[threading.Thread]:
    jobs.sync_companies()
    work = [(worker_life.beat, 60.0), (_fetch, 60.0), (files.delete_due, 60.0), (retention.tidy, 3600.0)]
    work += [(watch.look, 60.0)]
    work += [(queue.run_next, 1.0)] * HELPERS + [(_run_urgent, 1.0)] * URGENT_HELPERS
    threads = [threading.Thread(target=_repeat, args=(w, wait, stop), daemon=True) for w, wait in work]
    for thread in threads:
        thread.start()
    return threads


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO, format="%(levelname)s: %(message)s")
    db.check_role()
    stop = threading.Event()
    threads = start(stop)
    try:
        while any(t.is_alive() for t in threads):
            threads[0].join(1)
    except KeyboardInterrupt:
        stop.set()
