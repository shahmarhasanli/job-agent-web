"""The slow work beside the site: checks the job boards every hour and scores jobs.

uv run python -m app.worker     more than one may run at a time
"""

import logging
import threading

from app import models  # noqa: F401
from app.core import db
from app.features.jobs import service as jobs
from app.features.matching import ranking
from app.features.matching import service as matching

log = logging.getLogger(__name__)
SCORERS = 4  # people served at once


def _repeat(work, wait: float, stop: threading.Event) -> None:
    """Run `work` again and again, resting when it found nothing to do. Trouble never ends it."""
    while not stop.is_set():
        try:
            busy = work()
        except Exception:
            log.exception("%s failed", work.__name__)
            busy = False
        if not busy:
            stop.wait(wait)


def _fetch() -> bool:
    if checked := jobs.fetch_due():
        ranking.forget()
        log.info("Checked %s job boards", checked)
    return False


def start(stop: threading.Event) -> list[threading.Thread]:
    jobs.sync_companies()
    work = [(_fetch, 60.0)] + [(matching.run_next, 1.0)] * SCORERS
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
