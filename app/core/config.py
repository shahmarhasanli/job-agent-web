"""Settings, from JOBWEB_* environment variables."""

from functools import cache
from pathlib import Path
from typing import Literal, Self

from pydantic import SecretStr, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

ROOT = Path(__file__).resolve().parent.parent.parent
DEV_SECRET = "development-only-secret-not-for-production"


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_prefix="JOBWEB_", env_ignore_empty=True)

    environment: Literal["development", "production"] = "development"
    secret: SecretStr = SecretStr(DEV_SECRET)
    public_url: str = "http://localhost:5174"  # where people open the site
    database_url: SecretStr = SecretStr("postgresql+psycopg://jobweb_app:jobweb_app@127.0.0.1:5434/jobweb")
    # Only for migrations. The running app never needs it in production.
    owner_database_url: SecretStr = SecretStr("postgresql+psycopg://jobweb_owner:jobweb_owner@127.0.0.1:5434/jobweb")
    chrome_path: str = ""  # makes the PDF files; found by itself when installed in the usual place
    smtp_host: str = ""
    smtp_port: int = 587
    smtp_user: str = ""
    smtp_password: SecretStr = SecretStr("")
    email_from: str = ""
    model: str = "claude-opus-5-6"  # must have a price in llm.PRICES
    ai_monthly_usd: float = 100.0  # for the whole site; nothing can go over it
    ai_person_monthly_usd: float = 3.0
    admin_email: str = ""  # hears when half and 80% of the site's month is used
    google_client_id: str = ""
    google_client_secret: SecretStr = SecretStr("")

    @property
    def production(self) -> bool:
        return self.environment == "production"

    @property
    def google(self) -> bool:
        return bool(self.google_client_id and self.google_client_secret.get_secret_value())

    @model_validator(mode="after")
    def _safe_in_production(self) -> Self:
        if self.production:
            secret = self.secret.get_secret_value()
            missing = {
                "JOBWEB_SECRET (32 or more characters)": secret == DEV_SECRET or len(secret) < 32,
                "JOBWEB_PUBLIC_URL (https)": not self.public_url.startswith("https://"),
                "JOBWEB_SMTP_HOST": not self.smtp_host,
                "JOBWEB_EMAIL_FROM": not self.email_from,
                "JOBWEB_ADMIN_EMAIL": not self.admin_email,
                "JOBWEB_DATABASE_URL": "database_url" not in self.model_fields_set,
            }
            if any(missing.values()):
                raise ValueError("Production needs " + ", ".join(k for k, v in missing.items() if v))
        return self


@cache
def get_settings() -> Settings:
    return Settings()
