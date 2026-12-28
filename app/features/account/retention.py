"""Deletes what isn't needed any more: expired codes and sessions, and accounts nobody used for two years."""

import logging
from datetime import timedelta

from sqlalchemy import delete, select, update

from app.core import db, files, llm, mail
from app.core.config import get_settings
from app.core.ratelimit import RateLimit
from app.features.auth.models import LoginCode, SignIn, User

log = logging.getLogger(__name__)
# The privacy page names these times. Change both together.
UNUSED = timedelta(days=730)
NOTICE = timedelta(days=30)
EMAILS = {
    "en": (
        "Your account will be deleted in 30 days",
        "You haven't used your Job agent account for a long time. To protect your data, we'll delete the account and "
        "everything in it in 30 days.\n\nTo keep it, sign in before then: {url}\n\nIf you don't need it any more, "
        "you don't have to do anything.\n",
    ),
    "az": (
        "Hesabınız 30 gündən sonra silinəcək",
        "Job agent hesabınızdan çoxdandır istifadə etmirsiniz. Məlumatlarınızı qorumaq üçün hesabı və içindəki hər "
        "şeyi 30 gündən sonra siləcəyik.\n\nHesabı saxlamaq üçün o vaxta qədər daxil olun: {url}\n\nArtıq lazım "
        "deyilsə, heç nə etməyə ehtiyac yoxdur.\n",
    ),
}


def _warn() -> None:
    query = select(User).where(User.seen_at < db.now() - (UNUSED - NOTICE), User.warned_at.is_(None)).limit(50)
    with db.session() as s:
        unused = list(s.scalars(query))
    for user in unused:
        subject, text = EMAILS.get(user.language, EMAILS["en"])
        try:
            mail.send(user.email, subject, text.format(url=get_settings().public_url))
        except mail.MailFailed:
            log.warning("A deletion notice couldn't be emailed")
            return  # nobody is deleted without a notice; the next round tries again
        with db.session() as s:
            s.execute(update(User).where(User.id == user.id).values(warned_at=db.now()))


def tidy() -> bool:
    """Returns False: it never needs to run again at once."""
    _warn()
    now = db.now()
    with db.session() as s:
        for model in (LoginCode, SignIn, RateLimit):
            s.execute(delete(model).where(model.expires_at < now))
        gone = s.execute(delete(User).where(User.seen_at < now - UNUSED, User.warned_at < now - NOTICE)).rowcount
        llm.forget_inputs(s, llm.LlmUsage.at < now - llm.KEEP)
    files.delete_due()  # their CVs
    if gone:
        log.info("Deleted %s unused accounts", gone)
    return False
