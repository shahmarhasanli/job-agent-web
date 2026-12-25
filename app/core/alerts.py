"""Tells the owner by email when something on the site breaks. Never with a message that may hold personal data."""

import logging
import time
import traceback
from datetime import timedelta

from app.core import mail
from app.core.config import ROOT, get_settings

log = logging.getLogger("uvicorn.error")
AGAIN = timedelta(hours=6)  # the same trouble is emailed once in this time
_sent: dict[str, float] = {}  # for when the database itself is the trouble


def _first(key: str) -> bool:
    from app.core import ratelimit  # it imports the database, which must not be needed to send an alert

    now = time.monotonic()
    if now - _sent.get(key, -1e9) < AGAIN.total_seconds():
        return False
    _sent[key] = now
    try:
        ratelimit.enforce("alert", key, 1, AGAIN)  # other processes may have told it already
    except ratelimit.AppError:
        return False
    except Exception as e:
        log.error("The alert's counter failed: %s", type(e).__name__)
    return True


def tell(key: str, text: str) -> None:
    """Log trouble and email it. Only fixed words and names of things belong in `text`."""
    log.error("%s", text)
    to = get_settings().admin_email
    if to and _first(key):
        try:
            mail.send(to, f"Job agent: {key}", f"{text}\n\nThe same problem isn't emailed again for 6 hours.\n")
        except mail.MailFailed:
            log.error("The alert couldn't be emailed")


def failed(where: str, error: BaseException) -> None:
    """An unexpected error: its type and place in the code, but not its message."""
    frames = traceback.extract_tb(error.__traceback__)
    ours = [f for f in frames if str(ROOT / "app") in f.filename] or frames[-1:]
    place = f"{ours[-1].filename.removeprefix(str(ROOT))}:{ours[-1].lineno}" if ours else "unknown"
    kind = type(error).__name__
    path = "\n".join(f"  {f.filename}:{f.lineno} {f.name}" for f in frames)
    log.error("%s at\n%s", kind, path)
    tell(f"{where} failed", f"{where}: {kind} at {place}")
