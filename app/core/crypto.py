import hashlib
import hmac

from app.core.config import get_settings


def keyed_hash(purpose: str, value: str) -> str:
    """A hash that can't be guessed back without the server's secret, not even for short codes and emails."""
    secret = get_settings().secret.get_secret_value().encode()
    return hmac.new(secret, f"{purpose}\0{value}".encode(), hashlib.sha256).hexdigest()
