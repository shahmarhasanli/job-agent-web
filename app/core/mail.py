"""Sends email over SMTP. In development without SMTP, the email is printed in the server log instead."""

import logging
import smtplib
import ssl
from email.message import EmailMessage

from app.core.config import get_settings

log = logging.getLogger("uvicorn.error")


class MailFailed(Exception):
    pass


def send(to: str, subject: str, body: str) -> None:
    settings = get_settings()
    if not settings.smtp_host:
        if settings.production:
            raise MailFailed("No SMTP server is set")
        log.info("Development email to %s: %s\n%s", to, subject, body)
        return
    message = EmailMessage()
    message["From"], message["To"], message["Subject"] = settings.email_from, to, subject
    message.set_content(body)
    try:
        with smtplib.SMTP(settings.smtp_host, settings.smtp_port, timeout=15) as smtp:
            smtp.starttls(context=ssl.create_default_context())
            if settings.smtp_user:
                smtp.login(settings.smtp_user, settings.smtp_password.get_secret_value())
            smtp.send_message(message)
    except (OSError, smtplib.SMTPException) as e:
        raise MailFailed(type(e).__name__) from e
